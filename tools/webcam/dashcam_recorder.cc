#include "dashcam_recorder.h"

#include <sys/stat.h>
#include <dirent.h>
#include <unistd.h>
#include <algorithm>
#include <cstring>
#include <cstdio>
#include <cmath>
#include <chrono>
#include <iostream>
#include <vector>
#include <string>

// ============================================================
// 5x7 点阵字体：0-9 : - . 空格 + A-Z + / + < >
// 每行1byte，LSB=最左像素，7行/字符
// ============================================================
const uint8_t DashcamRecorder::FONT_5X7[] = {
  // '0' (index 0)
  0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E,
  // '1' (index 1)
  0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E,
  // '2' (index 2)
  0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F,
  // '3' (index 3)
  0x0E, 0x11, 0x01, 0x06, 0x01, 0x11, 0x0E,
  // '4' (index 4)
  0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02,
  // '5' (index 5)
  0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E,
  // '6' (index 6)
  0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E,
  // '7' (index 7)
  0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08,
  // '8' (index 8)
  0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E,
  // '9' (index 9)
  0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C,
  // ':' (index 10)
  0x00, 0x04, 0x04, 0x00, 0x04, 0x04, 0x00,
  // '-' (index 11)
  0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00,
  // '.' (index 12)
  0x00, 0x00, 0x00, 0x00, 0x00, 0x0C, 0x0C,
  // ' ' (index 13)
  0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
  // 'A' (index 14)
  0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11,
  // 'B' (index 15)
  0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E,
  // 'C' (index 16)
  0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E,
  // 'D' (index 17)
  0x1E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x1E,
  // 'E' (index 18)
  0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F,
  // 'F' (index 19)
  0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10,
  // 'G' (index 20)
  0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0E,
  // 'H' (index 21)
  0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11,
  // 'I' (index 22)
  0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x1F,
  // 'J' (index 23)
  0x07, 0x02, 0x02, 0x02, 0x12, 0x12, 0x0C,
  // 'K' (index 24)
  0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11,
  // 'L' (index 25)
  0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F,
  // 'M' (index 26)
  0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11,
  // 'N' (index 27)
  0x11, 0x19, 0x19, 0x15, 0x13, 0x13, 0x11,
  // 'O' (index 28)
  0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E,
  // 'P' (index 29)
  0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10,
  // 'Q' (index 30)
  0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D,
  // 'R' (index 31)
  0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11,
  // 'S' (index 32)
  0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E,
  // 'T' (index 33)
  0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04,
  // 'U' (index 34)
  0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E,
  // 'V' (index 35)
  0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04,
  // 'W' (index 36)
  0x11, 0x11, 0x11, 0x15, 0x15, 0x1B, 0x11,
  // 'X' (index 37)
  0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11,
  // 'Y' (index 38)
  0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04,
  // 'Z' (index 39)
  0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F,
  // '/' (index 40)
  0x01, 0x02, 0x02, 0x04, 0x08, 0x08, 0x10,
  // '<' (index 41)
  0x02, 0x04, 0x08, 0x10, 0x08, 0x04, 0x02,
  // '>' (index 42)
  0x08, 0x04, 0x02, 0x01, 0x02, 0x04, 0x08,
};

// ============================================================
// 中文 16x16 点阵字模（Noto Sans CJK SC 渲染生成）
// 每字 32 字节，每行 2 字节，MSB=最左像素
// 顺序：油 门 刹 车 左 右（与 CN_CHARS 一一对应）
// ============================================================
const uint8_t DashcamRecorder::FONT_CN_16X16[][32] = {
  // '油' (index 0)
  0x00,0x20, 0x30,0x20, 0x18,0x20, 0x00,0x20, 0x03,0xFE, 0x42,0x22, 0x72,0x22,
  0x12,0x22, 0x02,0x26, 0x03,0xFE, 0x02,0x22, 0x12,0x22, 0x12,0x22, 0x22,0x26,
  0x63,0xFE, 0x02,0x02,
  // '门' (index 1)
  0x13,0xFE, 0x18,0x06, 0x08,0x06, 0x60,0x06, 0x60,0x06, 0x60,0x06, 0x60,0x06,
  0x60,0x06, 0x60,0x06, 0x60,0x06, 0x60,0x06, 0x60,0x06, 0x60,0x06, 0x60,0x06,
  0x60,0x1C, 0x00,0x00,
  // '刹' (index 2)
  0x01,0x06, 0x32,0x26, 0x0E,0x26, 0x0E,0x26, 0x31,0x26, 0x4C,0x26, 0x0C,0x26,
  0x7F,0xA6, 0x0C,0x26, 0x0C,0x26, 0x2D,0x26, 0x2D,0x86, 0x4C,0x86, 0x0C,0x06,
  0x18,0x1C, 0x00,0x00,
  // '车' (index 3)
  0x02,0x00, 0x02,0x00, 0x06,0x00, 0x7F,0xFE, 0x0C,0x00, 0x08,0x80, 0x18,0x80,
  0x10,0x80, 0x3F,0xFC, 0x00,0x80, 0x00,0x80, 0x7F,0xFE, 0x00,0x80, 0x00,0x80,
  0x00,0x80, 0x00,0x80,
  // '左' (index 4)
  0x02,0x00, 0x02,0x00, 0x06,0x00, 0x7F,0xFE, 0x04,0x00, 0x04,0x00, 0x0C,0x00,
  0x0C,0x00, 0x0F,0xFC, 0x18,0x40, 0x10,0x40, 0x30,0x40, 0x60,0x40, 0x40,0x40,
  0x0F,0xFE, 0x00,0x00,
  // '右' (index 5)
  0x01,0x00, 0x02,0x00, 0x02,0x00, 0x7F,0xFE, 0x06,0x00, 0x04,0x00, 0x0C,0x00,
  0x08,0x00, 0x1F,0xFC, 0x1C,0x04, 0x28,0x04, 0x48,0x04, 0x08,0x04, 0x0C,0x04,
  0x0F,0xFC, 0x08,0x04,
};

const char *DashcamRecorder::CN_CHARS[] = {
  "油", "门", "刹", "车", "左", "右",
};

static int char_to_font_index(char ch) {
  switch (ch) {
    case '0': return 0;  case '1': return 1;  case '2': return 2;
    case '3': return 3;  case '4': return 4;  case '5': return 5;
    case '6': return 6;  case '7': return 7;  case '8': return 8;
    case '9': return 9;
    case ':': return 10; case '-': return 11;
    case '.': return 12; case ' ': return 13;
    case 'A': case 'a': return 14;
    case 'B': case 'b': return 15;
    case 'C': case 'c': return 16;
    case 'D': case 'd': return 17;
    case 'E': case 'e': return 18;
    case 'F': case 'f': return 19;
    case 'G': case 'g': return 20;
    case 'H': case 'h': return 21;
    case 'I': case 'i': return 22;
    case 'J': case 'j': return 23;
    case 'K': case 'k': return 24;
    case 'L': case 'l': return 25;
    case 'M': case 'm': return 26;
    case 'N': case 'n': return 27;
    case 'O': case 'o': return 28;
    case 'P': case 'p': return 29;
    case 'Q': case 'q': return 30;
    case 'R': case 'r': return 31;
    case 'S': case 's': return 32;
    case 'T': case 't': return 33;
    case 'U': case 'u': return 34;
    case 'V': case 'v': return 35;
    case 'W': case 'w': return 36;
    case 'X': case 'x': return 37;
    case 'Y': case 'y': return 38;
    case 'Z': case 'z': return 39;
    case '/': return 40;
    case '<': return 41;
    case '>': return 42;
    default:  return 13;
  }
}

// GearShifter 枚举 → 显示字符
// unknown=0 park=1 drive=2 neutral=3 reverse=4 sport=5 low=6 brake=7 eco=8 manumatic=9
static char gear_to_char(int gear) {
  switch (gear) {
    case 1: return 'P';
    case 2: return 'D';
    case 3: return 'N';
    case 4: return 'R';
    case 5: return 'S';
    case 6: return 'L';
    case 7: return 'B';
    case 8: return 'E';
    case 9: return 'M';
    default: return '-';
  }
}

// ============================================================
// 构造/析构
// ============================================================
DashcamRecorder::DashcamRecorder() {}

DashcamRecorder::~DashcamRecorder() {
  close();
}

// ============================================================
// init() - 初始化录制器并启动后台线程
// ============================================================
int DashcamRecorder::init(int width, int height, int fps, int segment_sec,
                          double max_storage_gb) {
  if (initialized_) {
    close();
  }

  width_ = width;
  height_ = height;
  fps_ = fps;
  segment_sec_ = segment_sec;
  max_storage_gb_ = max_storage_gb;

  // 输出目录：~/视频/dashcam/
  const char *home = getenv("HOME");
  if (!home) home = "/tmp";
  output_dir_ = std::string(home) + "/视频/dashcam/";

  // 创建目录
  std::string cmd = "mkdir -p '" + output_dir_ + "'";
  if (system(cmd.c_str()) != 0) {
    std::cerr << "[DASHCAM] Failed to create output dir: " << output_dir_ << std::endl;
  }

  // === 初始化MJPEG解码器（录制线程用）===
  const AVCodec *decode_codec = avcodec_find_decoder(AV_CODEC_ID_MJPEG);
  if (!decode_codec) {
    std::cerr << "[DASHCAM] MJPEG decoder not found" << std::endl;
    return -1;
  }
  decode_ctx_ = avcodec_alloc_context3(decode_codec);
  if (!decode_ctx_) return -1;
  decode_ctx_->width = width_;
  decode_ctx_->height = height_;
  if (avcodec_open2(decode_ctx_, decode_codec, nullptr) < 0) {
    std::cerr << "[DASHCAM] Failed to open MJPEG decoder" << std::endl;
    return -1;
  }

  // === 初始化MJPEG编码器 ===
  if (init_encoder() < 0) return -1;

  // === 分配帧缓冲 ===
  decoded_frame_ = av_frame_alloc();
  overlay_frame_ = av_frame_alloc();
  encode_pkt_ = av_packet_alloc();

  if (!decoded_frame_ || !overlay_frame_ || !encode_pkt_) return -1;

  // overlay_frame：YUV420P + JPEG色彩范围（编码器输入）
  overlay_frame_->format = AV_PIX_FMT_YUV420P;
  overlay_frame_->width = width_;
  overlay_frame_->height = height_;
  overlay_frame_->color_range = AVCOL_RANGE_JPEG;
  if (av_frame_get_buffer(overlay_frame_, 32) < 0) {
    std::cerr << "[DASHCAM] Failed to allocate overlay frame buffer" << std::endl;
    return -1;
  }

  // === 启动录制线程 ===
  recording_ = true;
  record_thread_ = std::thread(&DashcamRecorder::record_thread_func, this);

  initialized_ = true;
  segment_index_ = 0;
  std::cout << "[DASHCAM] Initialized: " << width_ << "x" << height_
            << "@" << fps_ << "fps, segment=" << segment_sec_
            << "s, max_storage=" << max_storage_gb_ << "GB (async mode)" << std::endl;

  // 启动时清理旧文件
  cleanup_old_files();

  return 0;
}

// ============================================================
// init_encoder() - 创建/重建 MJPEG 编码器
// init() 与每次分段切换时各调用一次。每段重建保证编码器内部状态
// (last_pts 等) 全新，避免上一段残留 PTS 导致 "Invalid pts <= last"。
// ============================================================
int DashcamRecorder::init_encoder() {
  if (encode_ctx_) {
    avcodec_free_context(&encode_ctx_);
  }
  const AVCodec *encode_codec = avcodec_find_encoder(AV_CODEC_ID_MJPEG);
  if (!encode_codec) {
    std::cerr << "[DASHCAM] MJPEG encoder not found" << std::endl;
    return -1;
  }
  encode_ctx_ = avcodec_alloc_context3(encode_codec);
  if (!encode_ctx_) return -1;
  encode_ctx_->width = width_;
  encode_ctx_->height = height_;
  // time_base 用简单分数 {1, fps}，PTS = 0,1,2,...
  encode_ctx_->time_base = (AVRational){1, fps_};
  encode_ctx_->framerate = (AVRational){fps_, 1};
  // 使用 YUV420P + color_range=JPEG 代替 deprecated YUVJ420P
  encode_ctx_->pix_fmt = AV_PIX_FMT_YUV420P;
  encode_ctx_->color_range = AVCOL_RANGE_JPEG;
  encode_ctx_->qmin = 4;
  encode_ctx_->qmax = 12;
  if (avcodec_open2(encode_ctx_, encode_codec, nullptr) < 0) {
    std::cerr << "[DASHCAM] Failed to open MJPEG encoder" << std::endl;
    avcodec_free_context(&encode_ctx_);
    return -1;
  }
  return 0;
}

// ============================================================
// write_frame() - 非阻塞，仅拷贝数据入队
// ============================================================
int DashcamRecorder::write_frame(const uint8_t *mjpeg_data, size_t mjpeg_size,
                                  uint64_t timestamp_ns,
                                  const DashcamOverlayInfo &info) {
  if (!initialized_ || !mjpeg_data || mjpeg_size == 0) return -1;

  {
    std::lock_guard<std::mutex> lock(queue_mutex_);
    // 队列满时丢弃最旧的帧（不影响实时性）
    if (frame_queue_.size() >= MAX_QUEUE_SIZE) {
      frame_queue_.pop();
    }
    frame_queue_.push({std::vector<uint8_t>(mjpeg_data, mjpeg_data + mjpeg_size),
                        timestamp_ns, info});
  }
  queue_cv_.notify_one();
  return 0;
}

// ============================================================
// close() - 停止录制线程并释放资源
// ============================================================
void DashcamRecorder::close() {
  if (recording_) {
    recording_ = false;
    queue_cv_.notify_all();
    if (record_thread_.joinable()) {
      record_thread_.join();
    }
  }

  if (sws_to_yuvj_) { sws_freeContext(sws_to_yuvj_); sws_to_yuvj_ = nullptr; }
  if (decode_ctx_) { avcodec_free_context(&decode_ctx_); }
  if (encode_ctx_) { avcodec_free_context(&encode_ctx_); }
  if (decoded_frame_) { av_frame_free(&decoded_frame_); }
  if (overlay_frame_) { av_frame_free(&overlay_frame_); }
  if (encode_pkt_) { av_packet_free(&encode_pkt_); }

  initialized_ = false;
}

// ============================================================
// record_thread_func() - 录制线程主循环
// ============================================================
void DashcamRecorder::record_thread_func() {
  std::cout << "[DASHCAM] Record thread started" << std::endl;

  while (recording_ || !frame_queue_.empty()) {
    FrameData frame;
    {
      std::unique_lock<std::mutex> lock(queue_mutex_);
      queue_cv_.wait(lock, [this] { return !frame_queue_.empty() || !recording_; });
      if (frame_queue_.empty()) continue;
      frame = std::move(frame_queue_.front());
      frame_queue_.pop();
    }

    process_frame(frame);
  }

  // 关闭当前分段（最终退出，需要 flush 编码器剩余帧）
  close_current_segment(true);
  std::cout << "[DASHCAM] Record thread exited" << std::endl;
}

// ============================================================
// process_frame() - 处理单帧：解码→水印→编码→写入MP4
// ============================================================
int DashcamRecorder::process_frame(const FrameData &frame) {
  // --- 1. 检查是否需要开启新分段 ---
  if (!fmt_ctx_ || (frame.timestamp_ns - segment_start_time_ns_) >=
      (uint64_t)segment_sec_ * 1000000000ULL) {
    close_current_segment();
    // 每次切换分段时检查磁盘空间，超限自动删除最旧文件
    cleanup_old_files();
    if (open_new_segment(frame.timestamp_ns) < 0) {
      return -1;
    }
    encode_pts_ = 0;  // 每段PTS从0开始
  }

  // --- 2. 解码MJPEG ---
  AVPacket decode_pkt;
  memset(&decode_pkt, 0, sizeof(decode_pkt));
  decode_pkt.data = const_cast<uint8_t*>(frame.data.data());
  decode_pkt.size = static_cast<int>(frame.data.size());

  int ret = avcodec_send_packet(decode_ctx_, &decode_pkt);
  if (ret < 0) {
    static int decode_send_err_count = 0;
    if (++decode_send_err_count <= 3)
      std::cerr << "[DASHCAM] avcodec_send_packet failed: " << ret << " (size=" << frame.data.size() << ")" << std::endl;
    return -1;
  }

  ret = avcodec_receive_frame(decode_ctx_, decoded_frame_);
  if (ret < 0) {
    if (ret != AVERROR(EAGAIN)) {
      static int decode_recv_err_count = 0;
      if (++decode_recv_err_count <= 3)
        std::cerr << "[DASHCAM] avcodec_receive_frame failed: " << ret << std::endl;
    }
    return -1;
  }

  // --- 3. 色彩空间转换 ---
  // MJPEG解码输出 YUVJ420P（deprecated format标签）→ 转换到 YUV420P+JPEG range
  AVPixelFormat src_fmt = (AVPixelFormat)decoded_frame_->format;

  // ✅ 消除 deprecated pixel format 警告：
  // YUVJ420P 和 YUV420P 内存布局相同，只是色彩范围标签不同
  // 对 sws_scale 来说，统一用 YUV420P 输入，通过 setColorspaceDetails 指定 range
  AVPixelFormat sws_src_fmt = (src_fmt == AV_PIX_FMT_YUVJ420P)
                               ? AV_PIX_FMT_YUV420P : src_fmt;

  if (!sws_to_yuvj_) {
    sws_to_yuvj_ = sws_getContext(
      decoded_frame_->width, decoded_frame_->height, sws_src_fmt,
      width_, height_, AV_PIX_FMT_YUV420P,
      SWS_BILINEAR, nullptr, nullptr, nullptr);
    // 设置色彩范围：源是 JPEG range (0-255)，输出也是 JPEG range
    int src_range = (src_fmt == AV_PIX_FMT_YUVJ420P) ? 1 : 0;
    int dst_range = 1;  // JPEG range (0-255)
    sws_setColorspaceDetails(sws_to_yuvj_,
      sws_getCoefficients(SWS_CS_DEFAULT), src_range,
      sws_getCoefficients(SWS_CS_DEFAULT), dst_range,
      0, 1 << 16, 1 << 16);
  }
  sws_scale(sws_to_yuvj_, decoded_frame_->data, decoded_frame_->linesize,
            0, decoded_frame_->height,
            overlay_frame_->data, overlay_frame_->linesize);

  // --- 4. 叠加水印：时间戳（左上）+ 车辆状态（车速/档位/踏板等） ---
  overlay_timestamp(overlay_frame_, frame.timestamp_ns);
  if (frame.info.valid) {
    overlay_vehicle_state(overlay_frame_, frame.info);
  }

  // --- 5. 编码YUVJ420P → MJPEG ---
  // ✅ 关键：PTS用简单递增计数器，匹配 encode_ctx_->time_base = {1, fps}
  overlay_frame_->pts = encode_pts_;

  ret = avcodec_send_frame(encode_ctx_, overlay_frame_);
  if (ret < 0) {
    static int encode_send_err_count = 0;
    if (++encode_send_err_count <= 20) {
      char errbuf[128] = {0};
      av_strerror(ret, errbuf, sizeof(errbuf));
      std::cerr << "[DASHCAM] avcodec_send_frame failed: " << ret
                << " (" << errbuf << ") pts=" << encode_pts_ << std::endl;
    }
    return -1;
  }

  ret = avcodec_receive_packet(encode_ctx_, encode_pkt_);
  if (ret < 0) {
    if (ret != AVERROR(EAGAIN)) {
      static int encode_recv_err_count = 0;
      if (++encode_recv_err_count <= 3)
        std::cerr << "[DASHCAM] avcodec_receive_packet failed: " << ret << std::endl;
    }
    return -1;
  }

  // --- 6. 写入MP4 ---
  // ✅ 关键修复：不覆盖编码器输出的PTS/DTS！
  // 编码器已按 time_base={1,fps} 正确设置了PTS
  encode_pkt_->stream_index = 0;

  // rescale 从编码器time_base到流time_base
  av_packet_rescale_ts(encode_pkt_, encode_ctx_->time_base, video_stream_->time_base);

  ret = av_write_frame(fmt_ctx_, encode_pkt_);
  av_packet_unref(encode_pkt_);

  // 每帧 flush 到磁盘，确保强杀时数据不丢失
  if (fmt_ctx_ && fmt_ctx_->pb) {
    avio_flush(fmt_ctx_->pb);
  }

  encode_pts_++;
  if (ret < 0) {
    static int write_err_count = 0;
    if (++write_err_count <= 3)
      std::cerr << "[DASHCAM] av_write_frame failed: " << ret << std::endl;
    return -1;
  }

  // 首帧写入成功时打印一次
  if (encode_pts_ == 1) {
    std::cout << "[DASHCAM] First frame written OK (" << width_ << "x" << height_ << ")" << std::endl;
  }

  return 0;
}

// ============================================================
// open_new_segment() - 开启新的MP4分段文件
// ============================================================
int DashcamRecorder::open_new_segment(uint64_t start_time_ns) {
  // 非首段：重建编码器。encode_ctx_ 跨段复用会保留上一段的 last_pts，
  // 而本段 encode_pts_ 从 0 开始，会触发 "Invalid pts(0) <= last(N)"，
  // 编码器拒绝所有帧并返回 AVERROR(EPERM)，新分段写不进任何帧。
  // 重建编码器可保证 last_pts 等内部状态全新。首段使用 init() 已创建的编码器。
  if (segment_index_ > 0) {
    if (init_encoder() < 0) return -1;
  }
  segment_index_++;

  segment_start_time_ns_ = start_time_ns;
  current_file_path_ = generate_filename(start_time_ns);

  int ret = avformat_alloc_output_context2(&fmt_ctx_, nullptr, nullptr,
                                            current_file_path_.c_str());
  if (ret < 0 || !fmt_ctx_) {
    std::cerr << "[DASHCAM] Failed to alloc output context" << std::endl;
    return -1;
  }

  // 添加视频流
  video_stream_ = avformat_new_stream(fmt_ctx_, nullptr);
  if (!video_stream_) {
    std::cerr << "[DASHCAM] Failed to create video stream" << std::endl;
    avformat_free_context(fmt_ctx_);
    fmt_ctx_ = nullptr;
    return -1;
  }

  // 从编码器复制参数
  ret = avcodec_parameters_from_context(video_stream_->codecpar, encode_ctx_);
  if (ret < 0) {
    std::cerr << "[DASHCAM] Failed to copy codec parameters" << std::endl;
    avformat_free_context(fmt_ctx_);
    fmt_ctx_ = nullptr;
    return -1;
  }

  // ✅ 关键修复：流time_base与编码器一致 {1, fps}
  video_stream_->time_base = encode_ctx_->time_base;

  // 打开输出文件
  if (!(fmt_ctx_->oformat->flags & AVFMT_NOFILE)) {
    ret = avio_open(&fmt_ctx_->pb, current_file_path_.c_str(), AVIO_FLAG_WRITE);
    if (ret < 0) {
      std::cerr << "[DASHCAM] Failed to open file: " << current_file_path_ << std::endl;
      avformat_free_context(fmt_ctx_);
      fmt_ctx_ = nullptr;
      return -1;
    }
  }

  // ✅ 使用 fragmented MP4：moov 在 header 就写入，每帧自动分片(moof+mdat)
  // 好处：即使进程被强杀，已录的视频也能正常播放（不需要 trailer）
  AVDictionary *opts = nullptr;
  av_dict_set(&opts, "movflags", "frag_keyframe+empty_moov+default_base_moof", 0);
  ret = avformat_write_header(fmt_ctx_, &opts);
  av_dict_free(&opts);
  if (ret < 0) {
    std::cerr << "[DASHCAM] Failed to write header" << std::endl;
    avformat_free_context(fmt_ctx_);
    fmt_ctx_ = nullptr;
    return -1;
  }

  std::cout << "[DASHCAM] New segment: " << current_file_path_ << std::endl;
  return 0;
}

// ============================================================
// close_current_segment() - 关闭当前分段文件
// ============================================================
int DashcamRecorder::close_current_segment(bool final_close) {
  if (!fmt_ctx_) return 0;

  // 仅在最终退出时 flush 编码器。
  // MJPEG 是纯帧内编码，无延迟缓冲帧，每帧 send_frame 后立即 receive_packet
  // 并写入，分段切换时编码器内没有残留帧，无需 flush。
  // 若在分段切换时调用 avcodec_send_frame(nullptr) 会把编码器置为 EOF 状态，
  // 后续 avcodec_send_frame 持续返回 AVERROR_EOF(-541478725)，新分段写不进任何帧。
  if (final_close && encode_ctx_) {
    avcodec_send_frame(encode_ctx_, nullptr);
    while (avcodec_receive_packet(encode_ctx_, encode_pkt_) == 0) {
      encode_pkt_->stream_index = 0;
      av_packet_rescale_ts(encode_pkt_, encode_ctx_->time_base, video_stream_->time_base);
      av_write_frame(fmt_ctx_, encode_pkt_);
      av_packet_unref(encode_pkt_);
    }
  }

  av_write_trailer(fmt_ctx_);

  if (!(fmt_ctx_->oformat->flags & AVFMT_NOFILE)) {
    avio_closep(&fmt_ctx_->pb);
  }

  avformat_free_context(fmt_ctx_);
  fmt_ctx_ = nullptr;
  video_stream_ = nullptr;

  // 注：编码器的内部状态重置在 open_new_segment() 中通过重建 encode_ctx_ 完成，
  // 此处不处理编码器。

  return 0;
}

// ============================================================
// generate_filename() - 生成分段文件名
// 格式：~/视频/dashcam/YYYY-MM-DD/dashcam_HH-MM-SS.mp4
// ============================================================
std::string DashcamRecorder::generate_filename(uint64_t time_ns) {
  time_t secs = time_ns / 1000000000LL;
  struct tm tm_buf;
  localtime_r(&secs, &tm_buf);

  char date_dir[32], filename[64];
  strftime(date_dir, sizeof(date_dir), "%Y-%m-%d", &tm_buf);
  strftime(filename, sizeof(filename), "dashcam_%H-%M-%S.mp4", &tm_buf);

  std::string full_dir = output_dir_ + date_dir + "/";
  mkdir(full_dir.c_str(), 0755);

  return full_dir + filename;
}

// ============================================================
// overlay_timestamp() - 在YUVJ420P帧上叠加时间戳水印
// 格式：YYYY-MM-DD HH:MM:SS.mmm
// 位置：左上角，白色文字+黑色阴影
// ============================================================
void DashcamRecorder::overlay_timestamp(AVFrame *frame, uint64_t timestamp_ns) {
  time_t secs = timestamp_ns / 1000000000LL;
  int millis = (timestamp_ns % 1000000000LL) / 1000000LL;
  struct tm tm_buf;
  localtime_r(&secs, &tm_buf);

  char time_str[32];
  strftime(time_str, sizeof(time_str), "%Y-%m-%d %H:%M:%S", &tm_buf);

  char full_str[40];
  snprintf(full_str, sizeof(full_str), "%s.%03d", time_str, millis);

  int scale = 3;
  int x_start = 16;
  int y_start = 16;

  // 先画黑色阴影（偏移2像素），再画白色文字
  for (int pass = 0; pass < 2; pass++) {
    int xoff = (pass == 0) ? 2 : 0;
    int yoff = (pass == 0) ? 2 : 0;
    uint8_t y_color = (pass == 0) ? 16 : 235;  // 黑/白

    int cur_x = x_start + xoff;
    int cur_y = y_start + yoff;

    for (const char *p = full_str; *p != '\0'; p++) {
      draw_char_yuv(
        frame->data[0], frame->linesize[0], frame->width,
        frame->data[1], frame->data[2], frame->linesize[1],
        *p, cur_x, cur_y, scale, y_color);
      cur_x += (FONT_W + 1) * scale;
    }
  }
}

// ============================================================
// draw_char_yuv() - 在YUV平面（YUVJ420P或YUV420P均可）绘制字符
// ============================================================
void DashcamRecorder::draw_char_yuv(uint8_t *y_plane, int y_stride, int width,
                                     uint8_t *u_plane, uint8_t *v_plane,
                                     int uv_stride, char ch, int x0, int y0,
                                     int scale, uint8_t y_color) {
  int font_idx = char_to_font_index(ch);
  if (font_idx < 0) return;

  const uint8_t u_color = 128;  // 中性色（无色偏）
  const uint8_t v_color = 128;

  for (int row = 0; row < FONT_H; row++) {
    uint8_t col_bits = FONT_5X7[font_idx * FONT_H + row];
    for (int col = 0; col < FONT_W; col++) {
      if (col_bits & (1 << (FONT_W - 1 - col))) {
        for (int sy = 0; sy < scale; sy++) {
          for (int sx = 0; sx < scale; sx++) {
            int px = x0 + col * scale + sx;
            int py = y0 + row * scale + sy;
            if (px >= 0 && px < width && py >= 0 && py < height_) {
              y_plane[py * y_stride + px] = y_color;
            }
          }
        }
      }
    }
  }

  // UV平面：字符覆盖区域设为中性色
  int uv_x0 = x0 / 2;
  int uv_y0 = y0 / 2;
  int uv_char_w = (FONT_W * scale + 1) / 2;
  int uv_char_h = (FONT_H * scale + 1) / 2;
  int uv_width = width / 2;
  int uv_height = height_ / 2;

  for (int uy = uv_y0; uy < uv_y0 + uv_char_h && uy < uv_height; uy++) {
    for (int ux = uv_x0; ux < uv_x0 + uv_char_w && ux < uv_width; ux++) {
      if (uy >= 0 && ux >= 0) {
        u_plane[uy * uv_stride + ux] = u_color;
        v_plane[uy * uv_stride + ux] = v_color;
      }
    }
  }
}

// ============================================================
// draw_string() - 绘制字符串（先黑阴影后文字），返回结束 x 坐标
// ============================================================
int DashcamRecorder::draw_string(AVFrame *frame, const char *str, int x0, int y0,
                                 int scale, uint8_t y_color) {
  for (int pass = 0; pass < 2; pass++) {
    int xoff = (pass == 0) ? 2 : 0;
    int yoff = (pass == 0) ? 2 : 0;
    uint8_t yc = (pass == 0) ? 16 : y_color;  // 阴影黑 / 文字色
    int cx = x0 + xoff, cy = y0 + yoff;
    for (const char *p = str; *p != '\0'; p++) {
      draw_char_yuv(frame->data[0], frame->linesize[0], frame->width,
                    frame->data[1], frame->data[2], frame->linesize[1],
                    *p, cx, cy, scale, yc);
      cx += (FONT_W + 1) * scale;
    }
  }
  return x0 + (int)strlen(str) * (FONT_W + 1) * scale;
}

// ============================================================
// draw_rect() - 绘制实心矩形（可指定 YUV 颜色）
// ============================================================
void DashcamRecorder::draw_rect(AVFrame *frame, int x0, int y0, int w, int h,
                                uint8_t y_color, uint8_t u_color, uint8_t v_color) {
  uint8_t *yp = frame->data[0];
  int ys = frame->linesize[0];
  uint8_t *up = frame->data[1], *vp = frame->data[2];
  int uvs = frame->linesize[1];
  for (int py = y0; py < y0 + h; py++) {
    if (py < 0 || py >= height_) continue;
    for (int px = x0; px < x0 + w; px++) {
      if (px < 0 || px >= width_) continue;
      yp[py * ys + px] = y_color;
    }
  }
  // UV 平面（2x2 下采样）
  int ux0 = x0 / 2, uy0 = y0 / 2;
  int uw = (w + 1) / 2, uh = (h + 1) / 2;
  int uwm = width_ / 2, uhm = height_ / 2;
  for (int uy = uy0; uy < uy0 + uh; uy++) {
    if (uy < 0 || uy >= uhm) continue;
    for (int ux = ux0; ux < ux0 + uw; ux++) {
      if (ux < 0 || ux >= uwm) continue;
      up[uy * uvs + ux] = u_color;
      vp[uy * uvs + ux] = v_color;
    }
  }
}

// ============================================================
// draw_bar() - 绘制填充条：深灰背景 + 彩色填充，fill 0..1
// ============================================================
void DashcamRecorder::draw_bar(AVFrame *frame, int x0, int y0, int w, int h,
                               float fill, uint8_t y_fill, uint8_t u_fill, uint8_t v_fill) {
  draw_rect(frame, x0, y0, w, h, 40, 128, 128);  // 背景：深灰中性
  int fw = (int)(w * fill);
  if (fw < 0) fw = 0;
  if (fw > w) fw = w;
  if (fw > 0) draw_rect(frame, x0, y0, fw, h, y_fill, u_fill, v_fill);
}

// ============================================================
// draw_circle() - 圆环
// ============================================================
void DashcamRecorder::draw_circle(AVFrame *frame, int cx, int cy, int r,
                                   int thickness, uint8_t y_color) {
  uint8_t *yp = frame->data[0];
  int ys = frame->linesize[0];
  uint8_t *up = frame->data[1], *vp = frame->data[2];
  int uvs = frame->linesize[1];
  for (int t = 0; t < thickness; t++) {
    int rr = r - t;
    if (rr < 0) break;
    int xx = 0, yy = rr;
    int dd = 1 - rr;
    while (xx <= yy) {
      int pts[8][2] = {
        {cx + xx, cy + yy}, {cx - xx, cy + yy},
        {cx + xx, cy - yy}, {cx - xx, cy - yy},
        {cx + yy, cy + xx}, {cx - yy, cy + xx},
        {cx + yy, cy - xx}, {cx - yy, cy - xx}
      };
      for (auto &p : pts) {
        if (p[0] >= 0 && p[0] < width_ && p[1] >= 0 && p[1] < height_) {
          yp[p[1] * ys + p[0]] = y_color;
          // 同时中性化UV，避免轮廓边缘的彩色渗色（消除模糊感）
          up[(p[1] / 2) * uvs + p[0] / 2] = 128;
          vp[(p[1] / 2) * uvs + p[0] / 2] = 128;
        }
      }
      xx++;
      if (dd < 0) {
        dd += 2 * xx + 1;
      } else {
        yy--;
        dd += 2 * (xx - yy) + 1;
      }
    }
  }
}

// ============================================================
// draw_disc() - 实心圆
// ============================================================
void DashcamRecorder::draw_disc(AVFrame *frame, int cx, int cy, int r,
                                 uint8_t y_color, uint8_t u_color, uint8_t v_color) {
  int r2 = r * r;
  for (int y = -r; y <= r; y++) {
    int dy2 = y * y;
    int dx_max = 0;
    for (int x = 0; x <= r; x++) {
      if (x * x + dy2 <= r2) dx_max = x;
      else break;
    }
    if (dx_max > 0) {
      draw_rect(frame, cx - dx_max, cy + y, dx_max * 2 + 1, 1,
                y_color, u_color, v_color);
    }
  }
}

// ============================================================
// draw_line() - Bresenham 直线
// ============================================================
void DashcamRecorder::draw_line(AVFrame *frame, int x0, int y0, int x1, int y1,
                                 int thickness, uint8_t y_color) {
  uint8_t *yp = frame->data[0];
  int ys = frame->linesize[0];
  uint8_t *up = frame->data[1], *vp = frame->data[2];
  int uvs = frame->linesize[1];
  int dx = abs(x1 - x0), sx = x0 < x1 ? 1 : -1;
  int dy = -abs(y1 - y0), sy = y0 < y1 ? 1 : -1;
  int err = dx + dy;
  int half_t = thickness / 2;
  while (true) {
    for (int oy = -half_t; oy <= half_t; oy++) {
      for (int ox = -half_t; ox <= half_t; ox++) {
        if (ox*ox + oy*oy > half_t*half_t + half_t) continue;
        int px = x0 + ox, py = y0 + oy;
        if (px >= 0 && px < width_ && py >= 0 && py < height_) {
          yp[py * ys + px] = y_color;
          up[(py / 2) * uvs + px / 2] = 128;
          vp[(py / 2) * uvs + px / 2] = 128;
        }
      }
    }
    if (x0 == x1 && y0 == y1) break;
    int e2 = 2 * err;
    if (e2 >= dy) { err += dy; x0 += sx; }
    if (e2 <= dx) { err += dx; y0 += sy; }
  }
}

// ============================================================
// draw_icon_bg() - 图标底座
// ============================================================
void DashcamRecorder::draw_icon_bg(AVFrame *frame, int x0, int y0, int w, int h,
                                    uint8_t y_fill) {
  draw_rect(frame, x0, y0, w, h, y_fill, 128, 128);
}

// ============================================================
// draw_string_cn() - 绘制中文字符串（16x16点阵，UTF-8）
// 仅渲染字模表中收录的字（油门刹车左右），未收录字节跳过
// 先画黑色阴影（偏移2px）再画文字色，返回结束 x 坐标
// ============================================================
int DashcamRecorder::draw_string_cn(AVFrame *frame, const char *str, int x0, int y0,
                                    int scale, uint8_t y_color) {
  static const int CN_COUNT = (int)(sizeof(CN_CHARS) / sizeof(CN_CHARS[0]));
  const uint8_t u_color = 128, v_color = 128;

  // 渲染单个中文字（idx 为 CN_CHARS 索引）
  auto draw_one = [&](int idx, int ox, int oy, uint8_t yc) {
    const uint8_t *glyph = FONT_CN_16X16[idx];
    uint8_t *yp = frame->data[0]; int ys = frame->linesize[0];
    uint8_t *up = frame->data[1], *vp = frame->data[2]; int uvs = frame->linesize[1];
    for (int row = 0; row < FONT_CN_H; row++) {
      uint8_t b0 = glyph[row * 2], b1 = glyph[row * 2 + 1];
      for (int col = 0; col < FONT_CN_W; col++) {
        uint8_t bits = (col < 8) ? b0 : b1;
        int bp = (col < 8) ? (7 - col) : (7 - (col - 8));
        if (bits & (1 << bp)) {
          for (int sy = 0; sy < scale; sy++) {
            for (int sx = 0; sx < scale; sx++) {
              int px = ox + col * scale + sx;
              int py = oy + row * scale + sy;
              if (px >= 0 && px < width_ && py >= 0 && py < height_)
                yp[py * ys + px] = yc;
            }
          }
        }
      }
    }
    // UV 平面中性化（消除彩色噪点）
    int ux0 = ox / 2, uy0 = oy / 2;
    int uw = (FONT_CN_W * scale + 1) / 2, uh = (FONT_CN_H * scale + 1) / 2;
    int uwm = width_ / 2, uhm = height_ / 2;
    for (int uy = uy0; uy < uy0 + uh && uy < uhm; uy++) {
      for (int ux = ux0; ux < ux0 + uw && ux < uwm; ux++) {
        if (uy >= 0 && ux >= 0) {
          up[uy * uvs + ux] = u_color;
          vp[uy * uvs + ux] = v_color;
        }
      }
    }
  };

  int char_count = 0;
  for (int pass = 0; pass < 2; pass++) {
    int xoff = (pass == 0) ? 2 : 0;
    int yoff = (pass == 0) ? 2 : 0;
    uint8_t yc = (pass == 0) ? 16 : y_color;  // 阴影黑 / 文字色
    int cx = x0 + xoff, cy = y0 + yoff;
    const char *p = str;
    while (*p) {
      int idx = -1;
      for (int i = 0; i < CN_COUNT; i++) {
        if (strncmp(p, CN_CHARS[i], 3) == 0) { idx = i; break; }
      }
      if (idx >= 0) {
        if (pass == 0) char_count++;
        draw_one(idx, cx, cy, yc);
        cx += FONT_CN_W * scale + 2;  // 字宽 + 2px 间距
        p += 3;
      } else {
        p++;  // 未收录字节，跳过避免死循环
      }
    }
  }
  return x0 + char_count * (FONT_CN_W * scale + 2);
}

// ============================================================
// 状态图标实现
// 容器统一 ICON_SIZE=64（32x32 放大 2 倍），坐标 (x0,y0) 为左上角
// 图标前景色：active=true 时 Y_ACC（白/绿/红），否则 Y_DIM
// ============================================================
const uint8_t Y_ACC = 235;     // 激活/白色
const uint8_t Y_DIM = 110;     // 未激活灰色
const uint8_t Y_GRN = 149, U_GRN = 44, V_GRN = 21;    // 绿色
const uint8_t Y_RED_ = 82, U_RED_ = 90, V_RED_ = 240;  // 红色
[[maybe_unused]] const uint8_t Y_BLU = 60, U_BLU = 200, V_BLU = 100;   // 蓝色

// 图标放大倍数：所有状态图标在 32x32 基础上整体放大 2 倍 → 64x64
const int ICON_SCALE = 2;
const int ICON_SIZE = 32 * ICON_SCALE;

// icon_steering - 方向盘 + 角度指示
int DashcamRecorder::icon_steering(AVFrame *frame, int x0, int y0,
                                    float steer_deg, bool active) {
  const int s = ICON_SCALE;
  draw_icon_bg(frame, x0, y0, ICON_SIZE, ICON_SIZE, active ? 50 : 24);
  int cx = x0 + 16 * s, cy = y0 + 16 * s;
  uint8_t c = active ? Y_ACC : Y_DIM;
  draw_circle(frame, cx, cy, 11 * s, 2 * s, c);
  draw_disc(frame, cx, cy, 3 * s, c);
  // 转向角度线：长度 8，方向按 steer_deg 旋转
  float rad = steer_deg * 3.14159265f / 180.0f;
  int ex = cx + (int)(8.0f * s * sinf(rad));
  int ey = cy - (int)(8.0f * s * cosf(rad));
  draw_line(frame, cx, cy, ex, ey, 2 * s, c);
  return x0 + ICON_SIZE;
}

// icon_ap - AP 巡航状态
int DashcamRecorder::icon_ap(AVFrame *frame, int x0, int y0, bool active) {
  const int s = ICON_SCALE;
  draw_icon_bg(frame, x0, y0, ICON_SIZE, ICON_SIZE, active ? 50 : 24);
  int cx = x0 + 16 * s, cy = y0 + 16 * s;
  uint8_t c = active ? Y_ACC : Y_DIM;
  draw_circle(frame, cx, cy, 12 * s, 2 * s, c);
  // 中心 "A" 字母（用 AP 文字直接画）
  char a = 'A', p = 'P';
  int ay = cy - 3 * s;
  draw_char_yuv(frame->data[0], frame->linesize[0], frame->width,
                frame->data[1], frame->data[2], frame->linesize[1],
                a, cx - 5 * s, ay, s, c);
  draw_char_yuv(frame->data[0], frame->linesize[0], frame->width,
                frame->data[1], frame->data[2], frame->linesize[1],
                p, cx + 1 * s, ay, s, c);
  return x0 + ICON_SIZE;
}

// icon_park - 自动驻车 P
int DashcamRecorder::icon_park(AVFrame *frame, int x0, int y0, bool active) {
  const int s = ICON_SCALE;
  draw_icon_bg(frame, x0, y0, ICON_SIZE, ICON_SIZE, active ? 50 : 24);
  int cx = x0 + 16 * s, cy = y0 + 16 * s;
  uint8_t c = active ? Y_GRN : Y_DIM;
  draw_circle(frame, cx, cy, 12 * s, 2 * s, c);
  draw_char_yuv(frame->data[0], frame->linesize[0], frame->width,
                frame->data[1], frame->data[2], frame->linesize[1],
                'P', cx - 3 * s, cy - 3 * s, s, c);
  return x0 + ICON_SIZE;
}

// icon_lead - 前车距离
int DashcamRecorder::icon_lead(AVFrame *frame, int x0, int y0,
                                bool valid, float dist_m) {
  const int s = ICON_SCALE;
  draw_icon_bg(frame, x0, y0, ICON_SIZE, ICON_SIZE, valid ? 50 : 24);
  int cx = x0 + 16 * s;
  uint8_t c = valid ? Y_GRN : Y_DIM;
  // 上方小车（俯视）：矩形车体
  draw_rect(frame, cx - 6 * s, y0 + 5 * s, 12 * s, 7 * s, c);
  // 挡风玻璃线
  draw_rect(frame, cx - 4 * s, y0 + 7 * s, 8 * s, 1 * s, 24);
  // 下方距离数字（小字）
  char buf[8];
  if (valid) {
    snprintf(buf, sizeof(buf), "%d", (int)dist_m);
    draw_string(frame, buf, cx - 3 * s, y0 + 16 * s, s, c);
  } else {
    draw_string(frame, "--", cx - 3 * s, y0 + 16 * s, s, c);
  }
  return x0 + ICON_SIZE;
}

// icon_throttle - 油门踏板（纵向填充条）
int DashcamRecorder::icon_throttle(AVFrame *frame, int x0, int y0, float fill) {
  const int s = ICON_SCALE;
  draw_icon_bg(frame, x0, y0, ICON_SIZE, ICON_SIZE, 24);
  // 横向条
  int bar_x = x0 + 4 * s, bar_w = 24 * s, bar_y = y0 + 4 * s, bar_h = 24 * s;
  draw_rect(frame, bar_x, bar_y, bar_w, bar_h, 40, 128, 128);
  // 限制 fill 在 [0,1] 范围，避免数据异常时绿条溢出图标底座
  if (fill < 0.0f) fill = 0.0f;
  if (fill > 1.0f) fill = 1.0f;
  int fw = (int)(bar_h * fill);
  if (fw < 0) fw = 0;
  if (fw > bar_h) fw = bar_h;
  if (fw > 0) draw_rect(frame, bar_x, bar_y + bar_h - fw, bar_w, fw,
                          Y_GRN, U_GRN, V_GRN);
  // "G" 标签
  draw_char_yuv(frame->data[0], frame->linesize[0], frame->width,
                frame->data[1], frame->data[2], frame->linesize[1],
                'G', x0 + 13 * s, y0 + 13 * s, s, Y_DIM);
  return x0 + ICON_SIZE;
}

// icon_brake - 刹车踏板
int DashcamRecorder::icon_brake(AVFrame *frame, int x0, int y0, float fill) {
  const int s = ICON_SCALE;
  draw_icon_bg(frame, x0, y0, ICON_SIZE, ICON_SIZE, 24);
  int bar_x = x0 + 4 * s, bar_w = 24 * s, bar_y = y0 + 4 * s, bar_h = 24 * s;
  draw_rect(frame, bar_x, bar_y, bar_w, bar_h, 40, 128, 128);
  // 限制 fill 在 [0,1] 范围，避免数据异常时红条溢出图标底座
  if (fill < 0.0f) fill = 0.0f;
  if (fill > 1.0f) fill = 1.0f;
  int fw = (int)(bar_h * fill);
  if (fw < 0) fw = 0;
  if (fw > bar_h) fw = bar_h;
  if (fw > 0) draw_rect(frame, bar_x, bar_y + bar_h - fw, bar_w, fw,
                          Y_RED_, U_RED_, V_RED_);
  draw_char_yuv(frame->data[0], frame->linesize[0], frame->width,
                frame->data[1], frame->data[2], frame->linesize[1],
                'B', x0 + 13 * s, y0 + 13 * s, s, Y_DIM);
  return x0 + ICON_SIZE;
}

// icon_blinker_l - 左转箭头
int DashcamRecorder::icon_blinker_l(AVFrame *frame, int x0, int y0, bool on) {
  const int s = ICON_SCALE;
  draw_icon_bg(frame, x0, y0, ICON_SIZE, ICON_SIZE, on ? 50 : 24);
  uint8_t c = on ? Y_GRN : Y_DIM;
  // 左箭头：<- 三角
  int cx = x0 + 8 * s, cy = y0 + 16 * s;
  // 横线
  draw_line(frame, cx, cy, cx + 16 * s, cy, 2 * s, c);
  // 三角头
  draw_line(frame, cx + 14 * s, cy - 5 * s, cx + 8 * s, cy, 2 * s, c);
  draw_line(frame, cx + 14 * s, cy + 5 * s, cx + 8 * s, cy, 2 * s, c);
  return x0 + ICON_SIZE;
}

// icon_blinker_r - 右转箭头
int DashcamRecorder::icon_blinker_r(AVFrame *frame, int x0, int y0, bool on) {
  const int s = ICON_SCALE;
  draw_icon_bg(frame, x0, y0, ICON_SIZE, ICON_SIZE, on ? 50 : 24);
  uint8_t c = on ? Y_GRN : Y_DIM;
  int cx = x0 + 8 * s, cy = y0 + 16 * s;
  draw_line(frame, cx, cy, cx + 16 * s, cy, 2 * s, c);
  draw_line(frame, cx + 2 * s, cy - 5 * s, cx + 8 * s, cy, 2 * s, c);
  draw_line(frame, cx + 2 * s, cy + 5 * s, cx + 8 * s, cy, 2 * s, c);
  return x0 + ICON_SIZE;
}

// icon_high_beam - 远光
int DashcamRecorder::icon_high_beam(AVFrame *frame, int x0, int y0, bool on) {
  const int s = ICON_SCALE;
  draw_icon_bg(frame, x0, y0, ICON_SIZE, ICON_SIZE, on ? 50 : 24);
  uint8_t c = on ? Y_BLU : Y_DIM;
  // 大灯
  draw_circle(frame, x0 + 8 * s, y0 + 16 * s, 4 * s, 2 * s, c);
  // 三道光线（向右）
  for (int i = 0; i < 3; i++) {
    int dy = -3 * s + i * 3 * s;
    draw_line(frame, x0 + 14 * s, y0 + 16 * s + dy, x0 + 26 * s,
              y0 + 16 * s + dy, 1 * s, c);
  }
  return x0 + ICON_SIZE;
}

// icon_low_beam - 近光
int DashcamRecorder::icon_low_beam(AVFrame *frame, int x0, int y0, bool on) {
  const int s = ICON_SCALE;
  draw_icon_bg(frame, x0, y0, ICON_SIZE, ICON_SIZE, on ? 50 : 24);
  uint8_t c = on ? Y_BLU : Y_DIM;
  draw_circle(frame, x0 + 8 * s, y0 + 16 * s, 4 * s, 2 * s, c);
  // 一道斜光
  draw_line(frame, x0 + 14 * s, y0 + 14 * s, x0 + 26 * s, y0 + 18 * s, 2 * s, c);
  return x0 + ICON_SIZE;
}

// icon_fog - 雾灯
int DashcamRecorder::icon_fog(AVFrame *frame, int x0, int y0, bool on) {
  const int s = ICON_SCALE;
  draw_icon_bg(frame, x0, y0, ICON_SIZE, ICON_SIZE, on ? 50 : 24);
  uint8_t c = on ? Y_BLU : Y_DIM;
  draw_circle(frame, x0 + 8 * s, y0 + 16 * s, 4 * s, 2 * s, c);
  // 波浪线（雾）
  int xb = x0 + 14 * s;
  for (int i = 0; i < 3; i++) {
    int yy = y0 + 13 * s + i * 4 * s;
    draw_line(frame, xb, yy, xb + 3 * s, yy - 1 * s, 1 * s, c);
    draw_line(frame, xb + 3 * s, yy - 1 * s, xb + 6 * s, yy, 1 * s, c);
    draw_line(frame, xb + 6 * s, yy, xb + 9 * s, yy - 1 * s, 1 * s, c);
  }
  return x0 + ICON_SIZE;
}

// icon_speed_limit - 限速圆标
int DashcamRecorder::icon_speed_limit(AVFrame *frame, int x0, int y0,
                                       int limit_kmh, bool active) {
  const int s = ICON_SCALE;
  draw_icon_bg(frame, x0, y0, ICON_SIZE, ICON_SIZE, 24);
  int cx = x0 + 16 * s, cy = y0 + 16 * s;
  uint8_t c = active ? Y_RED_ : Y_DIM;
  draw_circle(frame, cx, cy, 12 * s, 2 * s, c);
  char buf[8];
  snprintf(buf, sizeof(buf), "%d", limit_kmh);
  int len = (int)strlen(buf);
  int start_x = cx - len * 3 * s;
  draw_string(frame, buf, start_x, cy - 3 * s, s, c);
  return x0 + ICON_SIZE;
}

// ============================================================
// overlay_vehicle_state() - 车辆状态水印（图标式 UI）
// 右上：车速大字 + km/h + 限速标
// 底部一排图标：档位/AP/油门/刹车/方向盘/前车/P驻车/远近光/雾灯/转向灯
// ============================================================
void DashcamRecorder::overlay_vehicle_state(AVFrame *frame, const DashcamOverlayInfo &info) {
  const uint8_t Y_WHITE = 235;
  char buf[40];

  // ---------- 右上：车速 + KM/H ----------
  int speed_kmh = (int)(info.v_ego * 3.6f + 0.5f);
  snprintf(buf, sizeof(buf), "%d", speed_kmh);
  int speed_scale = 6;
  int sw = (int)strlen(buf) * (FONT_W + 1) * speed_scale;
  draw_string(frame, buf, width_ - 16 - sw, 16, speed_scale, Y_WHITE);
  int us = 2;
  int uw = 4 * (FONT_W + 1) * us;
  draw_string(frame, "KM/H", width_ - 16 - uw, 16 + 7 * speed_scale + 8, us, Y_WHITE);
  if (info.cruise_enabled) {
    int set_kmh = (int)(info.cruise_speed * 3.6f + 0.5f);
    snprintf(buf, sizeof(buf), "SET %d", set_kmh);
    int ss = 3;
    int setw = (int)strlen(buf) * (FONT_W + 1) * ss;
    draw_string(frame, buf, width_ - 16 - setw,
                16 + 7 * speed_scale + 8 + 7 * us + 8, ss, Y_WHITE);
  }
  // 限速标（车速左）
  int limit_y = 16;
  int limit_x = width_ - 16 - sw - 8 - ICON_SIZE;
  bool limit_active = speed_kmh > 100;
  icon_speed_limit(frame, limit_x, limit_y, 109, limit_active);

  // ---------- 底部一排图标 ----------
  int icon_y = height_ - 16 - ICON_SIZE;
  int icon_w = ICON_SIZE;
  int icon_gap = 8 * ICON_SCALE;
  int x = 16 * ICON_SCALE;

  // 档位
  draw_icon_bg(frame, x, icon_y, icon_w, icon_w, 24);
  int cxg = x + 16 * ICON_SCALE, cyg = icon_y + 16 * ICON_SCALE;
  uint8_t gear_c = (info.gear > 0) ? Y_WHITE : Y_DIM;
  draw_circle(frame, cxg, cyg, 12 * ICON_SCALE, 2 * ICON_SCALE, gear_c);
  draw_char_yuv(frame->data[0], frame->linesize[0], frame->width,
                frame->data[1], frame->data[2], frame->linesize[1],
                gear_to_char(info.gear), cxg - 3 * ICON_SCALE,
                cyg - 3 * ICON_SCALE, ICON_SCALE, gear_c);
  x += icon_w + icon_gap;

  x = icon_ap(frame, x, icon_y, info.cruise_enabled) + icon_gap;
  x = icon_throttle(frame, x, icon_y, info.gas) + icon_gap;
  x = icon_brake(frame, x, icon_y, info.brake) + icon_gap;
  x = icon_steering(frame, x, icon_y, info.steer_angle, info.steer_angle != 0) + icon_gap;
  x = icon_lead(frame, x, icon_y, info.lead_valid, info.lead_d_rel) + icon_gap;
  bool park_active = (info.brake_pressed && speed_kmh == 0);
  x = icon_park(frame, x, icon_y, park_active) + icon_gap;
  x = icon_high_beam(frame, x, icon_y, false) + icon_gap;
  x = icon_low_beam(frame, x, icon_y, true) + icon_gap;
  x = icon_fog(frame, x, icon_y, false) + icon_gap;
  x = icon_blinker_l(frame, x, icon_y, info.left_blinker) + icon_gap;
  x = icon_blinker_r(frame, x, icon_y, info.right_blinker) + icon_gap;
}

// ============================================================
// cleanup_old_files() - 清理旧文件，保持总大小不超过限制
// ============================================================
void DashcamRecorder::cleanup_old_files() {
  if (output_dir_.empty()) return;

  struct FileInfo {
    std::string path;
    time_t mtime;
    int64_t size;
  };

  std::vector<FileInfo> files;

  std::string find_cmd = "find '" + output_dir_ +
    "' -name 'dashcam_*.mp4' -printf '%T@ %s %p\\n' 2>/dev/null";

  FILE *fp = popen(find_cmd.c_str(), "r");
  if (!fp) return;

  char line[1024];
  while (fgets(line, sizeof(line), fp)) {
    FileInfo fi;
    double mtime_d;
    if (sscanf(line, "%lf %ld ", &mtime_d, &fi.size) == 2) {
      fi.mtime = (time_t)mtime_d;
      const char *p = line;
      while (*p && *p != ' ') p++;
      while (*p == ' ') p++;
      while (*p && *p != ' ') p++;
      while (*p == ' ') p++;
      fi.path = p;
      while (!fi.path.empty() && (fi.path.back() == '\n' || fi.path.back() == '\r'))
        fi.path.pop_back();
      files.push_back(std::move(fi));
    }
  }
  pclose(fp);

  if (files.empty()) return;

  int64_t total_size = 0;
  for (const auto &f : files) {
    total_size += f.size;
  }

  int64_t max_bytes = static_cast<int64_t>(max_storage_gb_ * 1024.0 * 1024.0 * 1024.0);

  if (total_size <= max_bytes) {
    std::cout << "[DASHCAM] Storage: " << (total_size / (1024 * 1024)) << "MB / "
              << max_storage_gb_ << "GB" << std::endl;
    return;
  }

  std::sort(files.begin(), files.end(),
            [](const FileInfo &a, const FileInfo &b) { return a.mtime < b.mtime; });

  for (const auto &f : files) {
    if (total_size <= max_bytes) break;
    if (unlink(f.path.c_str()) == 0) {
      std::cout << "[DASHCAM] Deleted old file: " << f.path
                << " (" << (f.size / (1024 * 1024)) << "MB)" << std::endl;
      total_size -= f.size;
    }
  }

  std::string rmdir_cmd = "find '" + output_dir_ +
    "' -type d -empty -not -path '" + output_dir_ + "' -delete 2>/dev/null";
  if (system(rmdir_cmd.c_str()) != 0) {
    std::cerr << "[DASHCAM] Failed to remove empty dirs under " << output_dir_ << std::endl;
  }

  std::cout << "[DASHCAM] Cleanup done, storage now: "
            << (total_size / (1024 * 1024)) << "MB" << std::endl;
}
