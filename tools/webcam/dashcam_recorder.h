#ifndef DASHCAM_RECORDER_H_
#define DASHCAM_RECORDER_H_

#include <string>
#include <cstdint>
#include <ctime>
#include <thread>
#include <mutex>
#include <condition_variable>
#include <atomic>
#include <queue>

extern "C" {
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/avutil.h>
#include <libavutil/opt.h>
#include <libavutil/imgutils.h>
#include <libswscale/swscale.h>
}

// ============================================================
// DashcamOverlayInfo - 随帧传递的水印数据
// 由 camerad 从 carState / radarState 提取，经 write_frame 传入录制线程
// ============================================================
struct DashcamOverlayInfo {
  bool valid = false;
  float v_ego = 0.0f;
  float a_ego = 0.0f;
  int gear = 0;
  float gas = 0.0f;
  float brake = 0.0f;
  bool gas_pressed = false;
  bool brake_pressed = false;
  float steer_angle = 0.0f;
  bool left_blinker = false;
  bool right_blinker = false;
  bool cruise_enabled = false;
  float cruise_speed = 0.0f;
  bool lead_valid = false;
  float lead_d_rel = 0.0f;
};

class DashcamRecorder {
public:
  DashcamRecorder();
  ~DashcamRecorder();

  int init(int width, int height, int fps, int segment_sec = 180,
           double max_storage_gb = 100.0);

  int write_frame(const uint8_t *mjpeg_data, size_t mjpeg_size,
                  uint64_t timestamp_ns,
                  const DashcamOverlayInfo &info = DashcamOverlayInfo{});

  void close();
  bool is_initialized() const { return initialized_; }

private:
  bool initialized_ = false;
  int width_ = 0;
  int height_ = 0;
  int fps_ = 0;
  int segment_sec_ = 180;
  double max_storage_gb_ = 100.0;
  std::string output_dir_;

  struct FrameData {
    std::vector<uint8_t> data;
    uint64_t timestamp_ns;
    DashcamOverlayInfo info;
  };
  static constexpr int MAX_QUEUE_SIZE = 10;
  std::queue<FrameData> frame_queue_;
  std::mutex queue_mutex_;
  std::condition_variable queue_cv_;
  std::atomic<bool> recording_{false};

  std::thread record_thread_;
  void record_thread_func();

  std::string current_file_path_;
  uint64_t segment_start_time_ns_ = 0;
  int64_t encode_pts_ = 0;
  int segment_index_ = 0;

  AVFormatContext *fmt_ctx_ = nullptr;
  AVStream *video_stream_ = nullptr;
  AVCodecContext *decode_ctx_ = nullptr;
  AVCodecContext *encode_ctx_ = nullptr;
  SwsContext *sws_to_yuvj_ = nullptr;

  AVFrame *decoded_frame_ = nullptr;
  AVFrame *overlay_frame_ = nullptr;
  AVPacket *encode_pkt_ = nullptr;

  int process_frame(const FrameData &frame);
  int open_new_segment(uint64_t start_time_ns);
  int close_current_segment(bool final_close = false);
  int init_encoder();
  std::string generate_filename(uint64_t time_ns);
  void overlay_timestamp(AVFrame *frame, uint64_t timestamp_ns);
  void overlay_vehicle_state(AVFrame *frame, const DashcamOverlayInfo &info);

  // 字形渲染
  void draw_char_yuv(uint8_t *y_plane, int y_stride, int width,
                     uint8_t *u_plane, uint8_t *v_plane, int uv_stride,
                     char ch, int x0, int y0, int scale, uint8_t y_color);
  int draw_string(AVFrame *frame, const char *str, int x0, int y0,
                  int scale, uint8_t y_color);
  int draw_string_cn(AVFrame *frame, const char *str, int x0, int y0,
                     int scale, uint8_t y_color);

  // 图元
  void draw_rect(AVFrame *frame, int x0, int y0, int w, int h,
                 uint8_t y_color, uint8_t u_color = 128, uint8_t v_color = 128);
  void draw_bar(AVFrame *frame, int x0, int y0, int w, int h,
                float fill, uint8_t y_fill, uint8_t u_fill = 128, uint8_t v_fill = 128);
  void draw_circle(AVFrame *frame, int cx, int cy, int r, int thickness,
                   uint8_t y_color);
  void draw_disc(AVFrame *frame, int cx, int cy, int r,
                 uint8_t y_color, uint8_t u_color = 128, uint8_t v_color = 128);
  void draw_line(AVFrame *frame, int x0, int y0, int x1, int y1, int thickness,
                 uint8_t y_color);
  void draw_icon_bg(AVFrame *frame, int x0, int y0, int w, int h,
                    uint8_t y_fill = 24);

  // 状态图标（统一 ICON_SIZE=64 容器，返回容器右边 x）
  int icon_steering(AVFrame *frame, int x0, int y0, float steer_deg, bool active);
  int icon_ap(AVFrame *frame, int x0, int y0, bool active);
  int icon_park(AVFrame *frame, int x0, int y0, bool active);
  int icon_lead(AVFrame *frame, int x0, int y0, bool valid, float dist_m);
  int icon_throttle(AVFrame *frame, int x0, int y0, float fill);
  int icon_brake(AVFrame *frame, int x0, int y0, float fill);
  int icon_blinker_l(AVFrame *frame, int x0, int y0, bool on);
  int icon_blinker_r(AVFrame *frame, int x0, int y0, bool on);
  int icon_high_beam(AVFrame *frame, int x0, int y0, bool on);
  int icon_low_beam(AVFrame *frame, int x0, int y0, bool on);
  int icon_fog(AVFrame *frame, int x0, int y0, bool on);
  int icon_speed_limit(AVFrame *frame, int x0, int y0, int limit_kmh, bool active);

  void cleanup_old_files();

  static const uint8_t FONT_5X7[];
  static const int FONT_W = 5;
  static const int FONT_H = 7;
  static const uint8_t FONT_CN_16X16[][32];
  static const char *CN_CHARS[];
  static const int FONT_CN_W = 16;
  static const int FONT_CN_H = 16;
};

#endif  // DASHCAM_RECORDER_H_
