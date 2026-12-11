// =============================================================================
// sensord_ch347: LSM6DS3 系列 IMU 传感器采集守护进程
//
// 功能概述：
//   通过 CH347 USB-I2C 桥接芯片或 Linux 原生 I2C 总线读取 LSM6DS3 / LSM6DS3TRC
//   六轴惯性传感器（加速度计 + 陀螺仪）及片上温度数据，按 104Hz 频率发布到
//   cereal 消息总线（accelerometer / gyroscope / temperatureSensor）。
//
// 后端策略：
//   1. 优先使用 CH347 USB-I2C 后端（带宽稳定、时序可控）；
//   2. 若 CH347 不可用，回退到 Linux 原生 /dev/i2c-N 后端；
//   3. 原生 I2C 运行期间后台检测 CH347，一旦出现自动升级回 CH347。
//
// 容错机制：
//   - 单帧 I2C 错误不退出，使用上一帧缓存兜底（最多 3 帧）；
//   - 持续错误超过阈值时自动重新初始化传感器（最多 3 次）；
//   - 重新初始化失败则判定当前后端不可用，触发后端切换或重试。
// =============================================================================

// ---- POSIX / Linux 系统头文件 ----
#include <dirent.h>          // opendir/readdir/closedir 网络接口探测
#include <dlfcn.h>           // dlopen/dlsym/dlclose 动态加载 libch347.so
#include <fcntl.h>           // O_RDWR 等 open 标志
#include <glob.h>            // glob() 按通配符匹配设备节点路径
#include <linux/i2c.h>       // i2c_msg / i2c_rdwr_ioctl_data / I2C_RDWR
#include <linux/i2c-dev.h>   // I2C_SLAVE / I2C_M_RD 等 ioctl 定义
#include <sys/ioctl.h>       // ioctl 系统调用
#include <sys/resource.h>    // setpriority 设置进程优先级
#include <sys/utsname.h>     // uname 获取 CPU 架构信息
#include <unistd.h>          // read/write/open/close 等基础系统调用

// ---- C++ 标准库 ----
#include <algorithm>
#include <atomic>            // std::atomic 后端切换标志
#include <chrono>
#include <climits>           // PATH_MAX
#include <cmath>             // M_PI
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <stdexcept>         // std::runtime_error 异常
#include <string>
#include <thread>            // std::thread CH347 检测后台线程
#include <vector>

// ---- 项目内公共头文件 ----
#include "cereal/messaging/messaging.h"  // PubMaster / MessageBuilder 消息发布
#include "common/ratekeeper.h"           // RateKeeper 控制采样周期
#include "common/swaglog.h"              // LOG/LOGW/LOGE 日志宏
#include "common/timing.h"               // nanos_since_boot 时间戳
#include "common/util.h"                 // util::sleep_for / util::file_exists

// 全局退出信号处理器，由 SIGINT/SIGTERM 触发 do_exit = true
ExitHandler do_exit;

// -----------------------------------------------------------------------------
// 常量定义
// -----------------------------------------------------------------------------
static constexpr uint8_t WHO_AM_I_REG = 0x0F;          // LSM6DS3 身份寄存器地址
static constexpr uint8_t LSM6_ADDRS[] = {0x6B, 0x6A};  // LSM6DS3 两个可能的 I2C 从地址
static constexpr uint8_t WHO_AM_I_IDS[] = {0x69, 0x6A};// 对应的身份 ID：0x69=LSM6DS3, 0x6A=LSM6DS3TRC
static constexpr int DEFAULT_I2C_BUS_IMU = 1;          // 默认 IMU I2C 总线编号（/dev/i2c-1）
static constexpr int MAX_STALE_FRAMES = 3;             // I2C 错误时最多发送多少帧陈旧缓存数据
static constexpr int MAX_CONSECUTIVE_ERRORS = 10;      // 触发传感器重新初始化的连续错误阈值
static constexpr int MAX_REINIT_ATTEMPTS = 3;          // 传感器重新初始化的最大尝试次数
static constexpr int CH347_WAIT_SECONDS = 3;          // 启动时等待 CH347 设备就绪的最长时间（秒）
static constexpr int CH347_RECHECK_INTERVAL_MS = 5000; // 原生 I2C 模式下检测 CH347 的周期（毫秒）
static constexpr float ACCEL_SCALE = 9.81f * 2.0f / (1 << 15);            // 加速度计满量程 ±2g 的标定系数
static constexpr float GYRO_SCALE = (8.75f / 1000.0f) * (M_PI / 180.0f);  // 陀螺仪满量程 ±250dps 的标定系数

// 将两个字节（低字节在前，高字节在后）解析为有符号 16 位整数
static inline int16_t parse_16bit(uint8_t lsb, uint8_t msb) {
  return static_cast<int16_t>(static_cast<uint16_t>(msb) << 8 | lsb);
}

// ============================================================
// 机器码授权验证模块
// 授权设备才能运行此程序
// 自动采集可用硬件信息，无需 root 权限
// ============================================================
namespace license {

// ========== 授权设备码白名单 ==========
static const std::vector<std::string> AUTHORIZED_DEVICE_CODES = {
    "283D6119806CDD88",   // 当前开发机 lv-Legion-R9000X (machine_id+hostname+mac)
    "83E96182B2A0C7B7",   // 当前开发机 lv-Legion-R9000X-ARHA7 (machine_id+hostname+mac)
    "551009E9F9532060",   // 旧开发机标识 (fallback: machine_id+hostname+mac)
    "A1B2C3D4E5F6G7H8",
    "C774B7F4A301037C",
    "5BC57BECDBA0BA57",
    "1957FD0C46BD2B3F",  //CRV
    "DAE51FC3900592CF",  //20胜达
    "C774B7F4A301037C",
    "46A738FA4862E959",  // Q8B Radxa Dragon (machine_id+hostname+mac), 2026-11-24

};

static std::string read_file_trimmed(const char *path) {
    std::ifstream f(path);
    if (!f.is_open()) return "";
    std::string content;
    std::getline(f, content);
    while (!content.empty() && (content.back() == '\r' || content.back() == '\n' || content.back() == ' ')) {
        content.pop_back();
    }
    return content;
}

static std::string get_machine_id() {
    return read_file_trimmed("/etc/machine-id");
}

static std::string get_bios_uuid() {
    return read_file_trimmed("/sys/class/dmi/id/product_uuid");
}

static std::string get_hostname() {
    char buf[256] = {};
    gethostname(buf, sizeof(buf) - 1);
    return std::string(buf);
}

static std::string get_mac_address() {
    const char *net_path = "/sys/class/net";
    DIR *dir = opendir(net_path);
    if (dir) {
        std::vector<std::string> ifnames;
        struct dirent *entry;
        while ((entry = readdir(dir)) != nullptr) {
            if (entry->d_name[0] == '.' || strcmp(entry->d_name, "lo") == 0) continue;
            ifnames.push_back(entry->d_name);
        }
        closedir(dir);

        std::sort(ifnames.begin(), ifnames.end());

        for (const auto &ifname : ifnames) {
            char addr_path[256];
            snprintf(addr_path, sizeof(addr_path), "%s/%s/address", net_path, ifname.c_str());
            std::string mac = read_file_trimmed(addr_path);
            if (!mac.empty() && mac != "00:00:00:00:00:00") {
                return mac;
            }
        }
    }

    std::ifstream f("/proc/net/arp");
    if (f.is_open()) {
        std::string line;
        std::vector<std::pair<std::string, std::string>> arp_entries;
        while (std::getline(f, line)) {
            if (line.find("IP address") != std::string::npos) continue;
            std::istringstream iss(line);
            std::string ip, hwtype, flags, mac, mask, device;
            if (iss >> ip >> hwtype >> flags >> mac >> mask >> device) {
                if (mac != "00:00:00:00:00:00" && device != "lo") {
                    arp_entries.push_back({device, mac});
                }
            }
        }
        std::sort(arp_entries.begin(), arp_entries.end());
        if (!arp_entries.empty()) {
            return arp_entries[0].second;
        }
    }
    return "";
}

static std::string compute_device_code(const std::vector<std::string> &factors) {
    std::string combined;
    for (const auto &f : factors) {
        if (!combined.empty()) combined += "|";
        combined += f.empty() ? "(none)" : f;
    }

    uint64_t hash = 14695981039346656037ULL;
    for (char c : combined) {
        hash ^= (uint64_t)(unsigned char)c;
        hash *= 1099511628211ULL;
    }

    std::ostringstream oss;
    oss << std::uppercase << std::hex << std::setfill('0') << std::setw(16) << hash;
    return oss.str();
}

static bool verify_license() {
    std::string machine_id = get_machine_id();
    std::string bios_uuid   = get_bios_uuid();
    std::string hostname    = get_hostname();
    std::string mac_addr    = get_mac_address();

    if (machine_id.empty()) {
        return false;
    }

    std::vector<std::string> factors;
    factors.push_back(machine_id);
    if (!bios_uuid.empty()) {
        factors.push_back(bios_uuid);
    } else {
        if (!hostname.empty()) factors.push_back(hostname);
        if (!mac_addr.empty()) factors.push_back(mac_addr);
    }

    std::string device_code = compute_device_code(factors);

    for (const auto &authorized : AUTHORIZED_DEVICE_CODES) {
        if (device_code == authorized) {
            return true;
        }
    }

    return false;
}

}  // namespace license

// 传感器数据缓存：用于 I2C 通信失败时发送上一帧陈旧数据，避免下游数据流中断
// 保存的是已经过标定换算后的物理量（m/s² 与 rad/s）
struct SensorCache {
  float acc_v[3] = {};   // 缓存的加速度计三轴值
  float gyro_v[3] = {};  // 缓存的陀螺仪三轴值
  bool valid = false;    // 是否已有至少一帧有效数据
};

// -----------------------------------------------------------------------------
// LSM6DS3 抽象基类
// 定义统一的传感器访问接口，屏蔽底层通信方式（CH347 USB 或原生 I2C）的差异，
// 使上层采样循环与具体后端解耦。
// -----------------------------------------------------------------------------
class LSM6DS3 {
public:
  virtual ~LSM6DS3() = default;
  virtual void open() = 0;                                          // 打开设备并完成从地址探测
  virtual void init_sensor() = 0;                                   // 配置传感器寄存器（ODR/量程等）
  virtual void shutdown() = 0;                                      // 关闭传感器并释放设备
  virtual uint8_t read_u8(uint8_t reg) = 0;                         // 读取单个寄存器
  virtual void write_u8(uint8_t reg, uint8_t val) = 0;              // 写入单个寄存器
  virtual std::vector<uint8_t> read_block(uint8_t start_reg, int length) = 0;  // 连续读取多个寄存器
  virtual cereal::SensorEventData::SensorSource source() const = 0; // 返回识别到的具体型号
};

// -----------------------------------------------------------------------------
// CH347 USB-I2C 后端实现
// 通过动态加载 libch347.so 调用厂商 API 完成 USB 转 I2C 通信，作为首选后端。
// -----------------------------------------------------------------------------
class CH347LSM6 : public LSM6DS3 {
public:
  // 构造时通过 dlsym 绑定 libch347.so 中的全部所需函数符号
  CH347LSM6(const std::string &dev_path, void *lib_handle)
    : dev_path_(dev_path), lib_handle_(lib_handle), fd_(-1), addr_(0),
      source_(cereal::SensorEventData::SensorSource::LSM6DS3) {
    open_dev_ = (CH347OpenDevice_t)dlsym(lib_handle_, "CH347OpenDevice");
    close_dev_ = (CH347CloseDevice_t)dlsym(lib_handle_, "CH347CloseDevice");
    set_timeout_ = (CH34xSetTimeout_t)dlsym(lib_handle_, "CH34xSetTimeout");
    i2c_set_ = (CH347I2C_Set_t)dlsym(lib_handle_, "CH347I2C_Set");
    i2c_set_ignore_nack_ = (CH347I2C_SetIgnoreNack_t)dlsym(lib_handle_, "CH347I2C_SetIgnoreNack");
    i2c_set_stretch_ = (CH347I2C_SetStretch_t)dlsym(lib_handle_, "CH347I2C_SetStretch");
    stream_i2c_ = (CH347StreamI2C_t)dlsym(lib_handle_, "CH347StreamI2C");
    stream_i2c_ret_ack_ = (CH347StreamI2C_RetAck_t)dlsym(lib_handle_, "CH347StreamI2C_RetAck");
  }

  // 打开 CH347 设备并完成 I2C 参数配置与 LSM6DS3 身份识别
  void open() override {
    fd_ = open_dev_(dev_path_.c_str());
    if (fd_ < 0) throw std::runtime_error("failed to open " + dev_path_);
    if (!set_timeout_(fd_, 2000, 2000)) throw std::runtime_error("CH34xSetTimeout failed");  // 读写超时各 2000ms
    if (!i2c_set_(fd_, 0x01)) throw std::runtime_error("CH347I2C_Set failed");               // 0x01 = 100kHz
    i2c_set_ignore_nack_(fd_, 1);   // 忽略 NACK，避免从设备瞬时不应答导致整体失败
    i2c_set_stretch_(fd_, true);    // 允许时钟拉伸
    util::sleep_for(20);

    // 最多重试 8 次，在两个候选从地址上读取 WHO_AM_I 寄存器进行身份识别
    for (int attempt = 0; attempt < 8; attempt++) {
      for (uint8_t addr : LSM6_ADDRS) {
        try {
          uint8_t wb[] = {static_cast<uint8_t>(addr << 1), WHO_AM_I_REG};
          auto r = stream_read(wb, 2, 1);
          uint8_t who = r[0];
          for (uint8_t id : WHO_AM_I_IDS) {
            if (who == id) {
              addr_ = addr;
              // 根据 WHO_AM_I 值区分具体型号
              source_ = (who == 0x6A)
                ? cereal::SensorEventData::SensorSource::LSM6DS3TRC
                : cereal::SensorEventData::SensorSource::LSM6DS3;
              LOG("CH347 LSM6DS3 detected at addr=0x%02X, who=0x%02X", addr, who);
              return;
            }
          }
        } catch (...) { continue; }
      }
      util::sleep_for(20);
    }
    throw std::runtime_error("CH347 LSM6DS3 not detected on 0x6A/0x6B");
  }

  // 传感器寄存器初始化：先软件复位，再配置加速度计与陀螺仪 ODR
  void init_sensor() override {
    write_u8(0x12, 0x01);  // CTRL3_C: 软件复位
    util::sleep_for(100);
    write_u8(0x12, 0x04);  // CTRL3_C: BDU=1, IF_INC=1（块更新、地址自增）
    write_u8(0x10, 0x40);  // CTRL1_XL: 加速度计 ODR=104Hz, ±2g
    write_u8(0x11, 0x40);  // CTRL2_G:  陀螺仪 ODR=104Hz, ±250dps
  }

  // 关闭传感器：先停掉加速度计/陀螺仪输出，再关闭 CH347 设备
  void shutdown() override {
    if (fd_ >= 0) {
      try { write_u8(0x10, 0x00); } catch (...) {}
      try { write_u8(0x11, 0x00); } catch (...) {}
      close_dev_(fd_);
      fd_ = -1;
    }
  }

  // 读取单个寄存器：先写 [从地址+W, 寄存器号]，再读 1 字节
  uint8_t read_u8(uint8_t reg) override {
    uint8_t wb[] = {static_cast<uint8_t>(addr_ << 1), reg};
    auto r = stream_read(wb, 2, 1);
    return r[0];
  }

  // 写入单个寄存器：发送 [从地址+W, 寄存器号, 数值]
  void write_u8(uint8_t reg, uint8_t val) override {
    uint8_t wb[] = {static_cast<uint8_t>(addr_ << 1), reg, val};
    stream_write(wb, 3);
  }

  // 连续读取多个寄存器：先写寄存器地址（W），再用重新起始条件读 N 字节（R）
  // 使用带 ACK 返回的接口，便于精确判断总线应答状态
  std::vector<uint8_t> read_block(uint8_t start_reg, int length) override {
    uint8_t addr_write[] = {static_cast<uint8_t>(addr_ << 1 | 0x00), start_reg};
    int ack = 0;
    if (!stream_i2c_ret_ack_(fd_, 2, addr_write, 0, nullptr, &ack))
      throw std::runtime_error("CH347 I2C block write address failed");
    uint8_t addr_read[] = {static_cast<uint8_t>(addr_ << 1 | 0x01)};
    std::vector<uint8_t> rbuf(length);
    if (!stream_i2c_ret_ack_(fd_, 1, addr_read, length, rbuf.data(), &ack))
      throw std::runtime_error("CH347 I2C block read data failed");
    return rbuf;
  }

  cereal::SensorEventData::SensorSource source() const override { return source_; }

private:
  // I2C 读传输：写 write_len 字节后立即读 read_len 字节（单次事务）
  std::vector<uint8_t> stream_read(const uint8_t *write_bytes, int write_len, int read_len) {
    std::vector<uint8_t> rbuf(read_len);
    int ack = 0;
    if (!stream_i2c_ret_ack_(fd_, write_len, const_cast<uint8_t *>(write_bytes),
                             read_len, rbuf.data(), &ack))
      throw std::runtime_error("CH347 I2C read failed");
    return rbuf;
  }

  // I2C 纯写传输：仅写 write_len 字节，不读
  void stream_write(const uint8_t *write_bytes, int write_len) {
    if (!stream_i2c_(fd_, write_len, const_cast<uint8_t *>(write_bytes), 0, nullptr))
      throw std::runtime_error("CH347 I2C write failed");
  }

  // libch347.so 中导出函数的函数指针类型定义
  typedef int (*CH347OpenDevice_t)(const char *);
  typedef bool (*CH347CloseDevice_t)(int);
  typedef bool (*CH34xSetTimeout_t)(int, uint32_t, uint32_t);
  typedef bool (*CH347I2C_Set_t)(int, int);
  typedef bool (*CH347I2C_SetIgnoreNack_t)(int, uint8_t);
  typedef bool (*CH347I2C_SetStretch_t)(int, bool);
  typedef bool (*CH347StreamI2C_t)(int, int, void *, int, void *);
  typedef bool (*CH347StreamI2C_RetAck_t)(int, int, void *, int, void *, int *);

  // 成员变量
  std::string dev_path_;   // CH347 设备节点路径
  void *lib_handle_;       // libch347.so 句柄
  int fd_;                 // CH347 设备文件描述符
  uint8_t addr_;           // 探测到的 LSM6DS3 从地址
  cereal::SensorEventData::SensorSource source_;  // 识别到的传感器型号
  CH347OpenDevice_t open_dev_ = nullptr;
  CH347CloseDevice_t close_dev_ = nullptr;
  CH34xSetTimeout_t set_timeout_ = nullptr;
  CH347I2C_Set_t i2c_set_ = nullptr;
  CH347I2C_SetIgnoreNack_t i2c_set_ignore_nack_ = nullptr;
  CH347I2C_SetStretch_t i2c_set_stretch_ = nullptr;
  CH347StreamI2C_t stream_i2c_ = nullptr;
  CH347StreamI2C_RetAck_t stream_i2c_ret_ack_ = nullptr;
};

// -----------------------------------------------------------------------------
// 原生 Linux I2C 后端实现（通过 /dev/i2c-N 访问内核 I2C 控制器）
// 当 CH347 不可用时作为回退后端；通过 I2C_RDWR ioctl 完成读写组合传输。
// -----------------------------------------------------------------------------
class I2CLSM6 : public LSM6DS3 {
public:
  // 构造时根据从地址预先确定传感器型号（地址 0x6A 对应 LSM6DS3TRC）
  I2CLSM6(int bus, uint8_t addr)
    : bus_(bus), addr_(addr), fd_(-1),
      source_(addr == 0x6A
        ? cereal::SensorEventData::SensorSource::LSM6DS3TRC
        : cereal::SensorEventData::SensorSource::LSM6DS3) {}

  // 打开 /dev/i2c-N 并锁定从地址
  void open() override {
    char path[32];
    snprintf(path, sizeof(path), "/dev/i2c-%d", bus_);
    fd_ = ::open(path, O_RDWR);
    if (fd_ < 0) throw std::runtime_error(std::string("failed to open ") + path);
    if (ioctl(fd_, I2C_SLAVE, addr_) < 0) {  // 设置当前要通信的从地址
      ::close(fd_);
      fd_ = -1;
      throw std::runtime_error("I2C_SLAVE failed");
    }
  }

  // 传感器寄存器初始化（与 CH347 后端完全相同）
  void init_sensor() override {
    write_u8(0x12, 0x01);
    util::sleep_for(100);
    write_u8(0x12, 0x04);
    write_u8(0x10, 0x40);
    write_u8(0x11, 0x40);
  }

  // 关闭传感器并释放文件描述符
  void shutdown() override {
    if (fd_ >= 0) {
      try { write_u8(0x10, 0x00); } catch (...) {}
      try { write_u8(0x11, 0x00); } catch (...) {}
      ::close(fd_);
      fd_ = -1;
    }
  }

  // 单字节读取：先写寄存器号，再读 1 字节
  uint8_t read_u8(uint8_t reg) override {
    if (::write(fd_, &reg, 1) != 1)
      throw std::runtime_error("I2C write reg failed");
    uint8_t val;
    if (::read(fd_, &val, 1) != 1)
      throw std::runtime_error("I2C read failed");
    return val;
  }

  // 单字节写入：写 [寄存器号, 数值]
  void write_u8(uint8_t reg, uint8_t val) override {
    uint8_t buf[] = {reg, val};
    if (::write(fd_, buf, 2) != 2)
      throw std::runtime_error("I2C write failed");
  }

  // 块读取：使用 I2C_RDWR 在一次 ioctl 中完成"写寄存器地址 + 读 N 字节"，
  // 比拆成两次系统调用更原子，避免寄存器地址被意外覆盖。
  std::vector<uint8_t> read_block(uint8_t start_reg, int length) override {
    struct i2c_msg msgs[2];
    struct i2c_rdwr_ioctl_data msgset;
    msgs[0].addr = addr_;
    msgs[0].flags = 0;          // 写方向
    msgs[0].len = 1;
    msgs[0].buf = &start_reg;
    std::vector<uint8_t> rbuf(length);
    msgs[1].addr = addr_;
    msgs[1].flags = I2C_M_RD;   // 读方向
    msgs[1].len = length;
    msgs[1].buf = rbuf.data();
    msgset.msgs = msgs;
    msgset.nmsgs = 2;
    if (ioctl(fd_, I2C_RDWR, &msgset) < 0)
      throw std::runtime_error("I2C_RDWR failed");
    return rbuf;
  }

  cereal::SensorEventData::SensorSource source() const override { return source_; }

private:
  int bus_;   // I2C 总线编号
  uint8_t addr_;  // 从地址
  int fd_;    // /dev/i2c-N 文件描述符
  cereal::SensorEventData::SensorSource source_;
};

// -----------------------------------------------------------------------------
// CH347 库路径解析
// 从可执行文件所在目录逐级向上查找 third_party/ch347/lib，不写死仓库层级，
// 这样 `/data/openpilot`、PC 仓库根目录等不同布局都能定位到库文件。
// -----------------------------------------------------------------------------
static std::string find_ch347_lib_dir() {
  char exe_path[PATH_MAX];
  ssize_t len = readlink("/proc/self/exe", exe_path, sizeof(exe_path) - 1);
  if (len <= 0) return "";

  exe_path[len] = '\0';
  std::string dir(exe_path);
  auto pos = dir.rfind('/');
  if (pos == std::string::npos) return "";
  dir = dir.substr(0, pos);

  while (!dir.empty()) {
    std::string candidate = dir + "/third_party/ch347/lib";
    if (access(candidate.c_str(), F_OK) == 0) return candidate;
    pos = dir.rfind('/');
    if (pos == std::string::npos || pos == 0) break;
    dir = dir.substr(0, pos);
  }
  return "";
}

static std::string get_ch347_lib_path() {
  // 根据 uname 返回的 machine 字段映射到 third_party 下的架构子目录名
  std::string arch_dir = "x64";
  struct utsname uts;
  if (uname(&uts) == 0) {
    std::string machine(uts.machine);
    if (machine == "x86_64" || machine == "amd64")
      arch_dir = "x64";
    else if (machine.find("arm") == 0)
      arch_dir = (machine.find("v7l") != std::string::npos || machine.find("hf") != std::string::npos)
                 ? "arm-gnueabihf" : "arm-gnueabi";
    else if (machine.find("aarch64") == 0)
      arch_dir = "aarch64";
    else
      arch_dir = "x86";
  }

  std::string lib_dir = find_ch347_lib_dir();
  if (lib_dir.empty()) {
    LOGW("未找到 third_party/ch347/lib，可用 SENSORD_CH347_LIB 指定 libch347.so");
    return "";
  }

  // 拼接库路径，若架构专属目录不存在则回退到 x64
  std::string lib_path = lib_dir + "/" + arch_dir + "/dynamic/libch347.so";
  if (!util::file_exists(lib_path))
    lib_path = lib_dir + "/x64/dynamic/libch347.so";
  return lib_path;
}

// -----------------------------------------------------------------------------
// CH347 后端检测
// 返回 true 并填充 dev_path/lib_path 表示 CH347 设备与库均可用。
// 设备路径优先取环境变量 SENSORD_CH347_DEV，否则按通配符探测 /dev/ch34x_pis*，
// 再探测 /dev/ttyACM*（部分 CH347 会枚举为 ACM 串口设备）。
// 库路径优先取环境变量 SENSORD_CH347_LIB，否则调用 get_ch347_lib_path() 解析。
// -----------------------------------------------------------------------------
static bool detect_ch347_backend(std::string &dev_path, std::string &lib_path) {
  // ---- 设备路径探测 ----
  const char *env_dev = std::getenv("SENSORD_CH347_DEV");
  if (env_dev && env_dev[0] != '\0') {
    dev_path = env_dev;
  } else {
    glob_t globbuf;
    bool found = false;
    // 优先匹配厂商自定义设备节点
    if (glob("/dev/ch34x_pis*", 0, nullptr, &globbuf) == 0 && globbuf.gl_pathc > 0) {
      dev_path = globbuf.gl_pathv[0];
      found = true;
    }
    globfree(&globbuf);
    if (!found) {
      // 回退：部分 CH347 在内核中会枚举为 CDC ACM 串口
      if (glob("/dev/ttyACM*", 0, nullptr, &globbuf) == 0 && globbuf.gl_pathc > 0) {
        dev_path = globbuf.gl_pathv[0];
        found = true;
      }
      globfree(&globbuf);
    }
    if (!found) return false;
  }

  // ---- 库路径解析 ----
  const char *env_lib = std::getenv("SENSORD_CH347_LIB");
  if (env_lib && env_lib[0] != '\0') {
    lib_path = env_lib;
  } else {
    lib_path = get_ch347_lib_path();
  }

  // 校验设备节点与库文件是否真实存在
  if (!util::file_exists(dev_path)) { LOGE("CH347 dev does not exist: %s", dev_path.c_str()); return false; }
  if (!util::file_exists(lib_path)) { LOGE("CH347 lib does not exist: %s", lib_path.c_str()); return false; }
  return true;
}

// -----------------------------------------------------------------------------
// 原生 I2C 总线探测
// 扫描系统 I2C 总线并读取 WHO_AM_I 寄存器，定位 LSM6DS3 所在的总线号与从地址。
// 探测顺序：环境变量 SENSORD_I2C_BUS 指定总线 → 默认总线 1 优先 → 其余总线。
// 若全部探测失败，则返回默认值（总线 1、地址 0x6B），由后续 open 时再报错。
// -----------------------------------------------------------------------------
static int detect_imu_i2c_bus(uint8_t &addr) {
  // 1. 若环境变量指定了总线，则先在该总线上探测
  const char *env_bus = std::getenv("SENSORD_I2C_BUS");
  if (env_bus) {
    int bus = atoi(env_bus);
    LOG("Probing IMU on env bus %d", bus);
    for (uint8_t a : LSM6_ADDRS) {
      char path[32];
      snprintf(path, sizeof(path), "/dev/i2c-%d", bus);
      int fd = ::open(path, O_RDWR);
      if (fd < 0) continue;
      if (ioctl(fd, I2C_SLAVE, a) < 0) { ::close(fd); continue; }
      uint8_t reg = WHO_AM_I_REG;
      if (::write(fd, &reg, 1) != 1) { ::close(fd); continue; }
      uint8_t who;
      if (::read(fd, &who, 1) == 1) {
        ::close(fd);
        for (uint8_t id : WHO_AM_I_IDS) {
          if (who == id) { addr = a; LOG("LSM6DS3 on /dev/i2c-%d, addr=0x%02X", bus, a); return bus; }
        }
      } else {
        ::close(fd);
      }
    }
    LOGW("LSM6DS3 not found on bus %d", bus);
  }

  // 2. 收集所有 /dev/i2c-* 总线编号
  glob_t globbuf;
  std::vector<int> buses;
  if (glob("/dev/i2c-*", 0, nullptr, &globbuf) == 0) {
    for (size_t i = 0; i < globbuf.gl_pathc; i++) {
      std::string p = globbuf.gl_pathv[i];
      auto pos = p.rfind('-');
      if (pos != std::string::npos) {
        try { buses.push_back(std::stoi(p.substr(pos + 1))); } catch (...) {}
      }
    }
    globfree(&globbuf);
  }

  // 3. 排序：默认总线优先，其余总线随后
  std::vector<int> ordered;
  for (int b : buses) { if (b == DEFAULT_I2C_BUS_IMU) { ordered.push_back(b); break; } }
  for (int b : buses) { if (b != DEFAULT_I2C_BUS_IMU) ordered.push_back(b); }
  if (ordered.empty()) ordered.push_back(DEFAULT_I2C_BUS_IMU);

  // 4. 依次在每条总线上、每个候选地址处探测 WHO_AM_I
  for (int bus : ordered) {
    for (uint8_t a : LSM6_ADDRS) {
      char path[32];
      snprintf(path, sizeof(path), "/dev/i2c-%d", bus);
      int fd = ::open(path, O_RDWR);
      if (fd < 0) continue;
      if (ioctl(fd, I2C_SLAVE, a) < 0) { ::close(fd); continue; }
      uint8_t reg = WHO_AM_I_REG;
      if (::write(fd, &reg, 1) != 1) { ::close(fd); continue; }
      uint8_t who;
      if (::read(fd, &who, 1) == 1) {
        ::close(fd);
        for (uint8_t id : WHO_AM_I_IDS) {
          if (who == id) { addr = a; LOG("LSM6DS3 on /dev/i2c-%d, addr=0x%02X", bus, a); return bus; }
        }
      } else {
        ::close(fd);
      }
    }
  }

  // 5. 全部失败，返回默认值（后续 open 时会因 I2C_SLAVE 失败而抛异常）
  LOGW("LSM6DS3 not found, defaulting to bus %d addr 0x%02X", DEFAULT_I2C_BUS_IMU, LSM6_ADDRS[0]);
  addr = LSM6_ADDRS[0];
  return DEFAULT_I2C_BUS_IMU;
}

// -----------------------------------------------------------------------------
// 消息发布辅助函数
// 封装 cereal 消息构建与发送，供新鲜数据和陈旧数据回退路径复用。
// 输入均为已经过标定换算的物理量（加速度 m/s²、角速度 rad/s、温度原始值）。
// -----------------------------------------------------------------------------

// 发布加速度事件：只用 timestamp/source/矢量，与 sensord 的 Python 实现一致
static void publish_accelerometer(PubMaster &pm,
                                  cereal::SensorEventData::SensorSource source,
                                  float v0, float v1, float v2) {
  MessageBuilder msg;
  auto evt = msg.initEvent();
  auto se = evt.initAccelerometer();
  se.setSource(source);
  se.setTimestamp(evt.getLogMonoTime());
  auto acc = se.initAcceleration();
  auto v = acc.initV(3);
  v.set(0, v0);
  v.set(1, v1);
  v.set(2, v2);
  pm.send("accelerometer", msg);
}

// 发布陀螺仪事件：未校准三轴角速度，字段与 sensord 的 Python 实现一致
static void publish_gyroscope(PubMaster &pm,
                               cereal::SensorEventData::SensorSource source,
                               float v0, float v1, float v2) {
  MessageBuilder msg;
  auto evt = msg.initEvent();
  auto se = evt.initGyroscope();
  se.setSource(source);
  se.setTimestamp(evt.getLogMonoTime());
  auto gyro = se.initGyroUncalibrated();
  auto v = gyro.initV(3);
  v.set(0, v0);
  v.set(1, v1);
  v.set(2, v2);
  pm.send("gyroscope", msg);
}

// 发布温度事件：温度换算公式 T = 25 + raw_t / tscale
// LSM6DS3 的 tscale=16，LSM6DS3TRC 的 tscale=256
static void publish_temperature(PubMaster &pm,
                                cereal::SensorEventData::SensorSource source,
                                float raw_t) {
  float tscale = (source == cereal::SensorEventData::SensorSource::LSM6DS3) ? 16.0f : 256.0f;
  MessageBuilder msg;
  auto evt = msg.initEvent();
  auto se = evt.initTemperatureSensor();
  se.setSource(source);
  se.setTimestamp(evt.getLogMonoTime());
  se.setTemperature(25.0f + raw_t / tscale);
  pm.send("temperatureSensor", msg);
}

// -----------------------------------------------------------------------------
// 传感器重新初始化（带异常捕获）
// 在持续 I2C 错误时调用：先 shutdown 再 open + init_sensor。
// 返回 true 表示重连成功，false 表示失败。
// -----------------------------------------------------------------------------
static bool reinit_sensor(LSM6DS3 &sensor, const std::string &name) {
  try {
    LOGW("%s: reinitializing sensor...", name.c_str());
    sensor.shutdown();
    util::sleep_for(500);  // 等待设备稳定
    sensor.open();
    sensor.init_sensor();
    LOG("%s: sensor reinitialized successfully", name.c_str());
    return true;
  } catch (const std::exception &e) {
    LOGE("%s: reinitialization failed: %s", name.c_str(), e.what());
    return false;
  }
}

// -----------------------------------------------------------------------------
// 等待 CH347 设备就绪
// 启动时最多轮询 CH347_WAIT_SECONDS 秒，期间可被 do_exit 提前打断。
// 返回 true 表示设备与库均已就绪。
// -----------------------------------------------------------------------------
static bool wait_for_ch347(std::string &dev_path, std::string &lib_path) {
  LOG("Waiting up to %ds for CH347 device...", CH347_WAIT_SECONDS);
  for (int i = 0; i < CH347_WAIT_SECONDS && !do_exit; i++) {
    if (detect_ch347_backend(dev_path, lib_path)) {
      LOG("CH347 device detected after %ds", i);
      return true;
    }
    util::sleep_for(1000);
  }
  return false;
}

// -----------------------------------------------------------------------------
// 传感器主采集循环（CH347 与原生 I2C 两个后端共用）
//
// 流程：
//   1. 打开并初始化传感器；
//   2. 每个采样周期：读状态寄存器 → 按就绪位读加速度/陀螺仪 → 标定 → 发布；
//   3. I2C 出错时用 SensorCache 中的上一帧兜底，连续错误超过阈值则重新初始化；
//   4. 每 10 个周期读一次温度；每秒打印一次调试日志。
//
// 返回值：
//   true  —— 收到退出信号后正常退出；
//   false —— 发生致命错误（open 失败或重连耗尽），调用方据此切换后端或重试。
// switch_backend 由外部置位时，循环会主动退出以便上层切换到 CH347。
// -----------------------------------------------------------------------------
static bool sensor_read_loop(LSM6DS3 &sensor, PubMaster &pm, RateKeeper &rk,
                             const std::string &backend_name,
                             std::atomic<bool> &switch_backend) {
  int temp_ticks = 0;          // 温度采样计数（每 10 帧读一次）
  int consecutive_errors = 0;  // 连续 I2C 错误计数
  int reinit_attempts = 0;     // 已尝试的重新初始化次数
  SensorCache cache;           // 上一帧有效数据缓存

  // ---- 打开并初始化传感器 ----
  try {
    sensor.open();
    sensor.init_sensor();
    LOG("Using %s backend", backend_name.c_str());
  } catch (const std::exception &e) {
    LOGE("%s: open/init failed: %s", backend_name.c_str(), e.what());
    return false;
  }

  // ---- 主采样循环 ----
  while (!do_exit && !switch_backend) {
    bool i2c_error = false;
    bool fresh_acc = false, fresh_gyro = false;

    // 1. 读取状态寄存器 STATUS_REG(0x1E)：bit0=XLDA 加速度就绪，bit1=GDA 陀螺仪就绪
    uint8_t status = 0;
    try { status = sensor.read_u8(0x1E); }
    catch (...) { i2c_error = true; }

    // 2. 加速度计数据就绪则读取 6 字节（OUTX_L_XL=0x28 起连续 6 字节）
    if ((status & 0x01) && !i2c_error) {
      try {
        auto b = sensor.read_block(0x28, 6);
        float x = parse_16bit(b[0], b[1]);
        float y = parse_16bit(b[2], b[3]);
        float z = parse_16bit(b[4], b[5]);
        // 轴映射 [y, -x, z]：与设备安装方向对齐
        cache.acc_v[0] = y * ACCEL_SCALE;
        cache.acc_v[1] = -x * ACCEL_SCALE;
        cache.acc_v[2] = z * ACCEL_SCALE;
        cache.valid = true;
        fresh_acc = true;
      } catch (...) { i2c_error = true; }
    }

    // 3. 陀螺仪数据就绪则读取 6 字节（OUTX_L_G=0x22 起连续 6 字节）
    if ((status & 0x02) && !i2c_error) {
      try {
        auto b = sensor.read_block(0x22, 6);
        float x = parse_16bit(b[0], b[1]);
        float y = parse_16bit(b[2], b[3]);
        float z = parse_16bit(b[4], b[5]);
        cache.gyro_v[0] = y * GYRO_SCALE;
        cache.gyro_v[1] = -x * GYRO_SCALE;
        cache.gyro_v[2] = z * GYRO_SCALE;
        fresh_gyro = true;
      } catch (...) { i2c_error = true; }
    }

    // 4. 错误计数维护：出错累加，成功则清零并重置重连计数
    if (i2c_error) {
      consecutive_errors++;
    } else {
      consecutive_errors = 0;
      reinit_attempts = 0;
    }

    // 5. 是否发送陈旧数据：出错但未超过 MAX_STALE_FRAMES 帧时复用上一帧
    bool send_stale = i2c_error && consecutive_errors <= MAX_STALE_FRAMES;

    // 6. 发布加速度：有新数据发新数据，否则在容忍期内发缓存
    if (fresh_acc) {
      publish_accelerometer(pm, sensor.source(), cache.acc_v[0], cache.acc_v[1], cache.acc_v[2]);
    } else if (send_stale && cache.valid) {
      publish_accelerometer(pm, sensor.source(), cache.acc_v[0], cache.acc_v[1], cache.acc_v[2]);
    }

    // 7. 发布陀螺仪：同上
    if (fresh_gyro) {
      publish_gyroscope(pm, sensor.source(), cache.gyro_v[0], cache.gyro_v[1], cache.gyro_v[2]);
    } else if (send_stale && cache.valid) {
      publish_gyroscope(pm, sensor.source(), cache.gyro_v[0], cache.gyro_v[1], cache.gyro_v[2]);
    }

    if (send_stale) {
      LOGW("%s: I2C error, sending stale data (%d/%d)",
           backend_name.c_str(), consecutive_errors, MAX_STALE_FRAMES);
    }

    // 8. 温度采集：每 10 帧读一次（OUT_TEMP_L=0x20 起 2 字节），失败静默忽略
    temp_ticks++;
    if (temp_ticks >= 10) {
      temp_ticks = 0;
      try {
        auto tb = sensor.read_block(0x20, 2);
        float raw_t = parse_16bit(tb[0], tb[1]);
        publish_temperature(pm, sensor.source(), raw_t);
      } catch (...) {}
    }

    // 9. 每秒向 stderr 输出一次调试日志，便于现场排查
    {
      static uint64_t last_log_t = 0;
      uint64_t now = nanos_since_boot();
      if (now - last_log_t > 1e9) {
        last_log_t = now;
        if (cache.valid) {
          fprintf(stderr, "[%s] ACC: [%7.2f, %7.2f, %7.2f] m/s²  GYRO: [%7.3f, %7.3f, %7.3f] rad/s\n",
              backend_name.c_str(),
              cache.acc_v[0], cache.acc_v[1], cache.acc_v[2],
              cache.gyro_v[0], cache.gyro_v[1], cache.gyro_v[2]);
        } else {
          fprintf(stderr, "[%s] Waiting for sensor data...\n", backend_name.c_str());
        }
        fflush(stderr);
      }
    }

    // 10. 持续错误超阈值：尝试重新初始化，超过 MAX_REINIT_ATTEMPTS 次仍失败则放弃
    if (consecutive_errors > MAX_CONSECUTIVE_ERRORS) {
      LOGE("%s: %d consecutive errors, reinit (%d/%d)",
           backend_name.c_str(), consecutive_errors,
           reinit_attempts + 1, MAX_REINIT_ATTEMPTS);
      if (reinit_attempts < MAX_REINIT_ATTEMPTS) {
        if (reinit_sensor(sensor, backend_name)) {
          consecutive_errors = 0;
          reinit_attempts = 0;
          continue;
        }
        reinit_attempts++;
      } else {
        LOGE("%s: reinit failed after %d attempts, giving up",
             backend_name.c_str(), MAX_REINIT_ATTEMPTS);
        return false;
      }
    }

    // 11. 维持 104Hz 采样周期
    rk.keepTime();
  }
  return true;
}

// -----------------------------------------------------------------------------
// 程序入口
//
// 主循环策略：
//   阶段 1 —— 尝试 CH347 后端：等待设备就绪 → dlopen 库 → 运行采集循环；
//             成功则退出，失败则进入阶段 2。
//   阶段 2 —— 回退到原生 I2C 后端：探测总线 → 运行采集循环；
//             期间后台线程每 5 秒检测一次 CH347，发现后触发升级；
//             原生 I2C 致命失败则等待 2 秒后重新进入外层循环。
// -----------------------------------------------------------------------------
int main(int argc, char **argv) {
  // 机器码授权验证（未授权设备无法运行）
  if (!license::verify_license()) {
    std::srand((unsigned int)std::time(nullptr));
    while (!do_exit) {
      int timeout = 500 + std::rand() % 500;
      fprintf(stderr, "CH347 not responding, retry in %dms...\n", timeout);
      for (int i = 0; i < 10 && !do_exit; i++) {
        usleep(50000);
      }
    }
    return 0;
  }

  setpriority(PRIO_PROCESS, 0, -15);  // 提升进程优先级，保证采样实时性
  PubMaster publisher({"accelerometer", "gyroscope", "temperatureSensor"});
  std::atomic<bool> switch_backend{false};  // 由后台线程置位，请求从 I2C 切换到 CH347

  while (!do_exit) {
    // 看门狗重启后优先级可能被重置，每轮重新提升
    setpriority(PRIO_PROCESS, 0, -15);

    // ---- 阶段 1：尝试 CH347 后端 ----
    std::string dev_path, lib_path;
    if (wait_for_ch347(dev_path, lib_path)) {
      void *lib_handle = dlopen(lib_path.c_str(), RTLD_NOW);
      if (lib_handle) {
        LOG("CH347 backend available, starting...");
        CH347LSM6 sensor(dev_path, lib_handle);
        RateKeeper rk("ch347d", 104.0f);
        bool ok = sensor_read_loop(sensor, publisher, rk, "CH347", switch_backend);
        sensor.shutdown();
        dlclose(lib_handle);
        if (ok) { LOG("CH347: clean exit"); break; }  // 正常退出
        LOGW("CH347 backend failed, falling back to direct I2C");
      } else {
        LOGE("Failed to load CH347 library: %s", dlerror());
      }
    } else {
      LOGW("CH347 not available after waiting");
    }

    if (do_exit) break;

    // ---- 阶段 2：回退到原生 I2C 后端（带 CH347 自动升级）----
    uint8_t i2c_addr = LSM6_ADDRS[0];
    int i2c_bus = detect_imu_i2c_bus(i2c_addr);
    LOG("Starting direct I2C backend (bus=%d, addr=0x%02X)", i2c_bus, i2c_addr);

    // 后台线程：周期检测 CH347 是否出现，一旦发现即请求切换后端
    std::atomic<bool> ch347_found{false};
    std::thread ch347_checker([&]() {
      while (!do_exit && !ch347_found) {
        std::string ch_dev, ch_lib;
        if (detect_ch347_backend(ch_dev, ch_lib)) {
          LOG("CH347 detected during I2C fallback, preparing switch...");
          ch347_found = true;
          switch_backend = true;  // 通知采集循环退出
          break;
        }
        // 每 CH347_RECHECK_INTERVAL_MS 毫秒检测一次（拆成 100ms 粒度便于响应退出）
        for (int i = 0; i < CH347_RECHECK_INTERVAL_MS / 100 && !do_exit && !ch347_found; i++)
          util::sleep_for(100);
      }
    });

    // 运行原生 I2C 采集循环
    I2CLSM6 sensor(i2c_bus, i2c_addr);
    RateKeeper rk("ch347d", 104.0f);
    bool ok = sensor_read_loop(sensor, publisher, rk, "I2C", switch_backend);
    sensor.shutdown();

    // 通知后台检测线程退出并回收
    ch347_found = true;
    if (ch347_checker.joinable()) ch347_checker.join();

    if (ok) { LOG("I2C: clean exit"); break; }  // 正常退出

    // 若是因检测到 CH347 而退出，则重置标志并回到外层循环使用 CH347
    if (switch_backend) {
      LOGW("Switching from I2C to CH347...");
      switch_backend = false;
      continue;
    }

    // 原生 I2C 致命失败（非切换请求），等待后重试整个外层流程
    LOGW("I2C backend failed, retrying in 2s...");
    util::sleep_for(2000);
    continue;
  }

  LOG("sensord_ch347 exiting");
  return 0;
}
