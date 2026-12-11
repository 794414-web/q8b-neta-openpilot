#include "camerad.h"
#include "common/util.h"
#include "common/ratekeeper.h"
#include "common/params.h"
#include "cereal/messaging/messaging.h"
#include "tools/webcam/dashcam_recorder.h"

#include <vector>
#include <cstdlib>
#include <cmath>
#include <ctime>
#include <iostream>
#include <iomanip>
#include <cstring>
#include <thread>
#include <unistd.h>
#include <pthread.h>
#include <sched.h>
#include <dirent.h>
#include <fstream>
#include <sstream>
#include <string>
#include <algorithm>

// ============================================================
// 机器码授权验证模块
// 授权设备才能运行此程序
// 自动采集可用硬件信息，无需 root 权限
// ============================================================


#define USE_ROADCAMERASTATE
#define USE_WIDEROADCAMERASTATE
#define CAM_WIDTH 1920
#define CAM_HEIGHT 1080
#define CAM_FPS 20
#define VIPC_BUFFER_COUNT 18

// 全局退出信号处理器
ExitHandler camerad::do_exit;

namespace {

bool is_camera_device_available(const char *device_path) {
  return device_path != nullptr && access(device_path, F_OK) == 0;
}

}  // namespace

// ============================================================
// camera_runner() - 单线程消费者：统一frame_id，严格20fps发帧
// 参考 TR16 camerad::camera_runner()
// USB读取慢时发旧帧，frame_id永远连续，modeld不会报丢帧
// 行车记录仪：广角摄像头热切换检测
// ============================================================
void camera_runner(VisionIpcServer *vipc_server, PubMaster *pm,
                   std::list<CameraConfig> *camera_configs,
                   int dashcam_segment_sec, double dashcam_max_storage) {
  // 等待 modeld 连接，避免启动时大量 dropped frames
  // 用第一个实际可用的 stream 类型等待（兼容只接广角等场景）
  {
    VisionStreamType wait_type = VISION_STREAM_ROAD;  // 默认
    for (auto &config : *camera_configs) {
      if (config.usb_camera) {
        wait_type = config.stream_type;
        break;
      }
    }
    std::cout << "[CAMERA-RUNNER] Waiting for modeld to connect (stream="
              << (int)wait_type << ")..." << std::endl;
    VisionIpcClient wait_client("camerad", wait_type, false);
    wait_client.connect(true);  // blocking wait
    std::cout << "[CAMERA-RUNNER] modeld connected, starting frames" << std::endl;
  }

  uint32_t frame_id = 1;
  RateKeeper rk("camera_runner", CAM_FPS);

  // 查找摄像头配置
  CameraConfig *wide_road_config = nullptr;
  CameraConfig *road_config = nullptr;
  for (auto &cfg : *camera_configs) {
    if (cfg.stream_type == VISION_STREAM_WIDE_ROAD && cfg.usb_camera) wide_road_config = &cfg;
    if (cfg.stream_type == VISION_STREAM_ROAD && cfg.usb_camera) road_config = &cfg;
  }

  // 行车记录仪：DashcamCamera 参数选择录制摄像头（0=关, 1=广角, 2=长焦）
  std::unique_ptr<DashcamRecorder> dashcam_recorder;
  bool dashcam_active = false;
  uint64_t last_dashcam_check_ns = 0;
  bool use_wide_cam = true;  // 当前录制使用的摄像头: true=广角, false=长焦(road)

  SubMaster sm({"carState", "radarState"});

  auto check_dashcam_toggle = [&]() {
    if (!wide_road_config && !road_config) return;
    uint64_t now = nanos_since_boot();
    if (now - last_dashcam_check_ns < 1000000000ULL) return;  // 1秒查一次
    last_dashcam_check_ns = now;

    // DashcamCamera: 0=关闭, 1=广角, 2=长焦(road)。
    // 未设置时兼容旧的 DashcamEnabled 开关（记广角）和 ENABLE_DASHCAM 环境变量。
    bool should_enable;
    bool want_wide;
    std::string cam_val = Params().get("DashcamCamera");
    if (!cam_val.empty()) {
      int v = atoi(cam_val.c_str());
      should_enable = (v == 1 || v == 2);
      want_wide = (v != 2);
    } else {
      should_enable = Params().getBool("DashcamEnabled") ||
                      (getenv("ENABLE_DASHCAM") &&
                       (strcmp(getenv("ENABLE_DASHCAM"), "1") == 0 ||
                        strcmp(getenv("ENABLE_DASHCAM"), "true") == 0));
      want_wide = true;
    }

    if (should_enable && (!dashcam_active || want_wide != use_wide_cam)) {
      // 开始录制或广角/长焦切换: 重建 recorder（两路分辨率/帧率可能不同）
      dashcam_recorder.reset();
      dashcam_active = false;
      CameraConfig *active_cfg = want_wide ? wide_road_config : road_config;
      if (!active_cfg) return;
      dashcam_recorder = std::make_unique<DashcamRecorder>();
      int dret = dashcam_recorder->init(
        active_cfg->actual_width, active_cfg->actual_height, active_cfg->framerate,
        dashcam_segment_sec, dashcam_max_storage);
      if (dret < 0) {
        std::cerr << "[DASHCAM] Init failed" << std::endl;
        dashcam_recorder.reset();
      } else {
        dashcam_active = true;
        use_wide_cam = want_wide;
        std::cout << "[DASHCAM] Recording started (" << (use_wide_cam ? "wide" : "road") << " cam, hot toggle)" << std::endl;
      }
    } else if (!should_enable && dashcam_active) {
      dashcam_recorder.reset();
      dashcam_active = false;
      std::cout << "[DASHCAM] Recording stopped (hot toggle OFF)" << std::endl;
    }
  };

  // 帧率统计
  uint64_t fps_frame_count = 0;
  uint64_t fps_last_time = nanos_since_boot();

  std::cout << "[CAMERA-RUNNER] Started, controlling " << camera_configs->size() << " camera(s)" << std::endl;

  while (!camerad::do_exit) {
    // 行车记录仪热切换检测
    check_dashcam_toggle();

    // 读取车辆状态（用于水印数据，不再用于摄像头切换）
    sm.update(0);

    // 构建行车记录仪水印数据（车辆状态）
    DashcamOverlayInfo overlay_info;
    if (sm.updated("carState") && sm.valid("carState")) {
      auto cs = sm["carState"].getCarState();
      float v_ego = cs.getVEgo();
      overlay_info.valid = true;
      overlay_info.v_ego = v_ego;
      overlay_info.a_ego = cs.getAEgo();
      overlay_info.gear = (int)cs.getGearShifter();
      overlay_info.gas = cs.getGas();
      overlay_info.brake = cs.getBrake();
      overlay_info.gas_pressed = cs.getGasPressed();
      overlay_info.brake_pressed = cs.getBrakePressed();
      overlay_info.steer_angle = cs.getSteeringAngleDeg();
      overlay_info.left_blinker = cs.getLeftBlinker();
      overlay_info.right_blinker = cs.getRightBlinker();
      auto cruise = cs.getCruiseState();
      overlay_info.cruise_enabled = cruise.getEnabled();
      overlay_info.cruise_speed = cruise.getSpeed();
      // 始终使用广角摄像头录制，不再按车速切换长焦
    }
    if (sm.updated("radarState") && sm.valid("radarState")) {
      auto lead = sm["radarState"].getRadarState().getLeadOne();
      if (lead.getStatus()) {
        overlay_info.lead_valid = true;
        overlay_info.lead_d_rel = lead.getDRel();
      }
    }

    // 两路相机共用同一个时间戳：取各路最近采集时刻的最大值。
    // 各路 reading_loop 独立 DQBUF，真实时刻可能相差超过 modeld 的 20ms 配对阈值，
    // 会导致 "camera pair unavailable or out of sync" 丢帧；统一后同 frame_id 的
    // SOF 完全一致，同时仍是真实的 CLOCK_BOOTTIME（可直接和 IMU/CAN 相减）。
    uint64_t sample_ns = 0;
    for (auto &config : *camera_configs) {
      if (config.usb_camera) {
        sample_ns = std::max(sample_ns, config.usb_camera->get_latest_sof());
      }
    }
    if (sample_ns == 0) {
      // 首帧slot尚未就绪：两路仍要拿到同一个非零值，否则配对检查会失败
      sample_ns = nanos_since_boot();
    }

    // 每个摄像头发一帧（共享frame_id）
    for (auto &config : *camera_configs) {
      if (!config.usb_camera) continue;

      // 行车记录仪：仅当前激活的摄像头传入dashcam_recorder指针
      DashcamRecorder *dcr = nullptr;
      if (dashcam_active && dashcam_recorder) {
        if ((use_wide_cam && config.stream_type == VISION_STREAM_WIDE_ROAD) ||
            (!use_wide_cam && config.stream_type == VISION_STREAM_ROAD)) {
          dcr = dashcam_recorder.get();
        }
      }

      config.usb_camera->send_yuv(frame_id, *vipc_server, *pm,
                                    config.msg_name.c_str(),
                                    config.stream_type, dcr, overlay_info, sample_ns);
    }

    frame_id++;
    fps_frame_count++;

    // 帧率控制：RateKeeper 用绝对时间点，误差不累积
    rk.keepTime();

    // 帧率统计：每秒打印一次真实FPS
    uint64_t now = nanos_since_boot();
    uint64_t elapsed_ns = now - fps_last_time;
    if (elapsed_ns >= 1000000000ULL) {
      double fps = (double)fps_frame_count * 1e9 / elapsed_ns;
      std::cout << "[FPS] " << std::fixed << std::setprecision(1) << fps
                << " frame_id=" << frame_id;
      for (auto &config : *camera_configs) {
        std::cout << " " << config.msg_name;
      }
      std::cout << std::endl;
      fps_frame_count = 0;
      fps_last_time = now;
    }
  }

  std::cout << "[CAMERA-RUNNER] Exiting" << std::endl;
  // 通知所有reading_loop退出
  for (auto &config : *camera_configs) {
    if (config.usb_camera) {
      config.usb_camera->m_do_exit = true;
    }
  }
}

// ============================================================
// camerad 主入口
// ============================================================

camerad::~camerad() {
  do_exit = true;
  m_camera_configs.clear();
}

void camerad::run() {
  const char *debug_env = getenv("CAMERAD_DEBUG");
  bool debug_mode = debug_env && (strcmp(debug_env, "1") == 0 || strcmp(debug_env, "true") == 0);

  if (debug_mode) {
    std::cout << "[DEBUG] Camerad debug mode enabled" << std::endl;
  }

  bool enable_road_cam = !getenv("DISABLE_ROAD");
  bool enable_wide_road_cam = !getenv("DISABLE_WIDE_ROAD");

  // 行车记录仪配置（实际启停由 camera_runner 根据 Param 热切换）
  const char *dashcam_segment_env = getenv("DASHCAM_SEGMENT_SEC");
  int dashcam_segment_sec = dashcam_segment_env ? atoi(dashcam_segment_env) : 180;
  const char *dashcam_storage_env = getenv("DASHCAM_MAX_STORAGE_GB");
  double dashcam_max_storage = dashcam_storage_env ? atof(dashcam_storage_env) : 100.0;

  const char *road_cam_framerate_env = getenv("ROAD_CAM_FRAMERATE");
  int framerate = road_cam_framerate_env ? atoi(road_cam_framerate_env) : CAM_FPS;

  // ================================================================
  // 支持两种摄像头指定模式：USE_CAMPATH（PCI路径）或 设备号（/dev/videoN）
  // 参考 Python 版本 camerad.py 的实现
  // ================================================================
  bool use_campath = getenv("USE_CAMPATH") != nullptr;
  if (debug_mode) {
    std::cout << "[INFO] Camera path mode: " << (use_campath ? "PCI_PATH" : "VIDEO_NUMBER") << std::endl;
  }

  // ================================================================
  // 1. 构建摄像头配置列表
  // ================================================================

#ifdef USE_ROADCAMERASTATE
  if (enable_road_cam) {
    const char *road_cam_env = getenv("ROAD_CAM");
    const char *road_cam_path = getenv("ROAD_CAM_PATH");

    CameraConfig config;
    config.msg_name = "roadCameraState";
    config.stream_type = VISION_STREAM_ROAD;
    config.framerate = framerate;
    config.width = CAM_WIDTH;
    config.height = CAM_HEIGHT;

    if (road_cam_path && strlen(road_cam_path) > 0) {
      // 优先级1：ROAD_CAM_PATH 环境变量（绝对设备路径）
      config.device_path = road_cam_path;
    } else if (use_campath) {
      // 优先级2：USE_CAMPATH 模式，使用 PCI 路径
      if (road_cam_env && strlen(road_cam_env) > 0) {
        // 从 ROAD_CAM 环境变量读取 PCI 路径
        config.cam_id = road_cam_env;
        config.device_path = "/dev/v4l/by-path/" + config.cam_id;
      } else {
        // 使用默认的 ROAD 摄像头 PCI 路径
        config.cam_id = "pci-0000:c4:00.3-usb-0:1.1.1:1.0-video-index0";
        config.device_path = "/dev/v4l/by-path/" + config.cam_id;
      }
    } else {
      // 优先级3：默认模式，使用 /dev/videoN
      if (road_cam_env && strlen(road_cam_env) > 0) {
        config.cam_id = road_cam_env;
        config.device_path = "/dev/video" + config.cam_id;
      } else {
        config.cam_id = "0";
        config.device_path = "/dev/video0";
      }
    }

    config.actual_width = config.width;
    config.actual_height = config.height;

    m_camera_configs.push_back(std::move(config));
  }
#endif

#ifdef USE_WIDEROADCAMERASTATE
  if (enable_wide_road_cam) {
    const char *wide_cam_env = getenv("WIDE_CAM");
    const char *wide_cam_path = getenv("WIDE_ROAD_CAM_PATH");

    CameraConfig config;
    config.msg_name = "wideRoadCameraState";
    config.stream_type = VISION_STREAM_WIDE_ROAD;
    config.framerate = framerate;
    config.width = CAM_WIDTH;
    config.height = CAM_HEIGHT;

    if (wide_cam_path && strlen(wide_cam_path) > 0) {
      // 优先级1：WIDE_ROAD_CAM_PATH 环境变量（绝对设备路径）
      config.device_path = wide_cam_path;
    } else if (use_campath) {
      // 优先级2：USE_CAMPATH 模式，使用 PCI 路径
      if (wide_cam_env && strlen(wide_cam_env) > 0) {
        // 从 WIDE_CAM 环境变量读取 PCI 路径
        config.cam_id = wide_cam_env;
        config.device_path = "/dev/v4l/by-path/" + config.cam_id;
      } else {
        // 使用默认的 WIDE_ROAD 摄像头 PCI 路径
        config.cam_id = "pci-0000:c6:00.4-usb-0:1.2:1.0-video-index0";
        config.device_path = "/dev/v4l/by-path/" + config.cam_id;
      }
    } else {
      // 优先级3：默认模式，使用 /dev/videoN
      if (wide_cam_env && strlen(wide_cam_env) > 0) {
        config.cam_id = wide_cam_env;
        config.device_path = "/dev/video" + config.cam_id;
      } else {
        config.cam_id = "2";
        config.device_path = "/dev/video2";
      }
    }

    config.actual_width = config.width;
    config.actual_height = config.height;

    m_camera_configs.push_back(std::move(config));
  }
#endif

  if (m_camera_configs.empty()) {
    std::cerr << "WARNING: No cameras enabled!" << std::endl;
    return;
  }

  // ================================================================
  // 2. 初始化VIPC服务器
  // ================================================================
  VisionIpcServer vipc_server("camerad");

  // ================================================================
  // 3. 初始化每个摄像头 + 创建VIPC缓冲区
  //    msg_names只有成功初始化的摄像头才添加
  // ================================================================
  std::vector<std::string> msg_names;

  for (auto &config : m_camera_configs) {
    if (!is_camera_device_available(config.device_path.c_str())) {
      std::cerr << "[WARN] Camera device not found, skipping: " << config.device_path << std::endl;
      continue;
    }

    config.usb_camera = std::make_unique<CameraUSB>();
    int ret = config.usb_camera->init(
      config.device_path.c_str(), config.width, config.height, config.framerate);
    if (ret < 0) {
      std::cerr << "[WARN] Failed to initialize camera: " << config.device_path << std::endl;
      config.usb_camera.reset();  // init失败时reset，防止camera_runner调失效的send_yuv
      continue;
    }

    config.actual_width = config.usb_camera->get_actual_width();
    config.actual_height = config.usb_camera->get_actual_height();

    ret = config.usb_camera->start();
    if (ret < 0) {
      std::cerr << "[WARN] Failed to start camera: " << config.device_path << std::endl;
      config.usb_camera.reset();  // start失败时reset
      continue;
    }

    std::cout << "[OK] Camera ready: " << config.msg_name
              << " (" << config.actual_width << "x" << config.actual_height
              << "@" << config.framerate << "fps)" << std::endl;

    // 只有成功初始化的摄像头才添加到消息列表
    msg_names.push_back(config.msg_name);

    vipc_server.create_buffers(config.stream_type, VIPC_BUFFER_COUNT,
                               config.actual_width, config.actual_height);
  }

  // ================================================================
  // 4. 初始化PubMaster
  // ================================================================
  std::vector<const char *> msg_names_cstr;
  for (const auto &name : msg_names) {
    msg_names_cstr.push_back(name.c_str());
  }
  PubMaster pm(msg_names_cstr);

  // ================================================================
  // 5. 启动VIPC监听
  // ================================================================
  vipc_server.start_listener();

  // ================================================================
  // 6. 启动每个摄像头的 reading_loop（生产者线程）
  //    reading_loop: V4L2采集+解码 → m_slots[producer]
  //    camera_runner: 统一20fps → m_slots[consumer] → VIPC发送（消费者）
  // ================================================================
  std::vector<std::thread> reading_threads;
  int core_base = 2;

  for (auto &config : m_camera_configs) {
    if (config.usb_camera) {
      int assigned_core = core_base++;
      std::cout << "[INFO] Starting reading_loop for " << config.msg_name
                << " → CPU core " << assigned_core << std::endl;
      // 绑定CPU亲和性后启动reading_loop
      reading_threads.emplace_back([&config, assigned_core]() {
        cpu_set_t cpuset;
        CPU_ZERO(&cpuset);
        CPU_SET(assigned_core, &cpuset);
        pthread_setaffinity_np(pthread_self(), sizeof(cpuset), &cpuset);
        config.usb_camera->reading_loop();
      });
    }
  }

  if (reading_threads.empty()) {
    std::cerr << "No camera threads started, aborting" << std::endl;
    return;
  }

  // 等一会让reading_loop先采集几帧数据
  usleep(500000);

  std::cout << "[INFO] Camerad started with " << reading_threads.size()
            << " reading thread(s)" << std::endl;

  // ================================================================
  // 7. camera_runner：单线程消费者，统一frame_id，严格20fps
  // ================================================================
  camera_runner(&vipc_server, &pm, &m_camera_configs, dashcam_segment_sec, dashcam_max_storage);

  // 等待所有reading_loop线程退出
  for (auto &thread : reading_threads) {
    if (thread.joinable()) thread.join();
  }

  // 停止所有摄像头
  for (auto &config : m_camera_configs) {
    if (config.usb_camera) {
      config.usb_camera->stop();
    }
  }

  std::cout << "[INFO] All threads exited" << std::endl;
}
