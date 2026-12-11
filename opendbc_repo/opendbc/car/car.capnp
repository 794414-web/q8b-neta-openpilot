using Cxx = import "./include/c++.capnp";
$Cxx.namespace("cereal");

@0x8e2af1e708af8b8d;

# ******* events causing controls state machine transition *******

# IMPORTANT: This struct is to not be modified so old logs can be parsed
struct OnroadEventDEPRECATED @0x9b1657f34caf3ad3 {
  name @0 :EventName;

  # event types
  enable @1 :Bool;
  noEntry @2 :Bool;
  warning @3 :Bool;   # alerts presented only when  enabled or soft disabling
  userDisable @4 :Bool;
  softDisable @5 :Bool;
  immediateDisable @6 :Bool;
  preEnable @7 :Bool;
  permanent @8 :Bool; # alerts presented regardless of openpilot state
  overrideLateral @10 :Bool;
  overrideLongitudinal @9 :Bool;

  enum EventName @0xbaa8c5d505f727de {
    canError @0;
    steerUnavailable @1;
    wrongGear @4;
    doorOpen @5;
    seatbeltNotLatched @6;
    espDisabled @7;
    wrongCarMode @8;
    steerTempUnavailable @9;
    reverseGear @10;
    buttonCancel @11;
    buttonEnable @12;
    pedalPressed @13;  # exits active state
    preEnableStandstill @73;  # added during pre-enable state with brake
    gasPressedOverride @108;  # added when user is pressing gas with no disengage on gas
    steerOverride @114;
    cruiseDisabled @14;
    speedTooLow @17;
    outOfSpace @18;
    overheat @19;
    calibrationIncomplete @20;
    calibrationInvalid @21;
    calibrationRecalibrating @117;
    controlsMismatch @22;
    pcmEnable @23;
    pcmDisable @24;
    radarFault @26;
    brakeHold @28;
    parkBrake @29;
    manualRestart @30;
    joystickDebug @34;
    longitudinalManeuver @124;
    steerTempUnavailableSilent @35;
    resumeRequired @36;
    preDriverDistracted @37;
    promptDriverDistracted @38;
    driverDistracted @39;
    preDriverUnresponsive @43;
    promptDriverUnresponsive @44;
    driverUnresponsive @45;
    belowSteerSpeed @46;
    lowBattery @48;
    accFaulted @51;
    sensorDataInvalid @52;
    commIssue @53;
    commIssueAvgFreq @109;
    tooDistracted @54;
    posenetInvalid @55;
    preLaneChangeLeft @57;
    preLaneChangeRight @58;
    laneChange @59;
    lowMemory @63;
    stockAeb @64;
    ldw @65;
    carUnrecognized @66;
    invalidLkasSetting @69;
    speedTooHigh @70;
    laneChangeBlocked @71;
    relayMalfunction @72;
    stockFcw @74;
    startup @75;
    startupNoCar @76;
    startupNoControl @77;
    startupNoSecOcKey @125;
    startupMaster @78;
    fcw @79;
    steerSaturated @80;
    belowEngageSpeed @84;
    noGps @85;
    wrongCruiseMode @87;
    modeldLagging @89;
    deviceFalling @90;
    fanMalfunction @91;
    cameraMalfunction @92;
    cameraFrameRate @110;
    processNotRunning @95;
    dashcamMode @96;
    selfdriveInitializing @98;
    usbError @99;
    cruiseMismatch @106;
    canBusMissing @111;
    selfdrivedLagging @112;
    resumeBlocked @113;
    steerTimeLimit @115;
    vehicleSensorsInvalid @116;
    locationdTemporaryError @103;
    locationdPermanentError @118;
    paramsdTemporaryError @50;
    paramsdPermanentError @119;
    actuatorsApiUnavailable @120;
    espActive @121;
    personalityChanged @122;
    aeb @123;

    radarCanErrorDEPRECATED @15;
    communityFeatureDisallowedDEPRECATED @62;
    radarCommIssueDEPRECATED @67;
    driverMonitorLowAccDEPRECATED @68;
    gasUnavailableDEPRECATED @3;
    dataNeededDEPRECATED @16;
    modelCommIssueDEPRECATED @27;
    ipasOverrideDEPRECATED @33;
    geofenceDEPRECATED @40;
    driverMonitorOnDEPRECATED @41;
    driverMonitorOffDEPRECATED @42;
    calibrationProgressDEPRECATED @47;
    invalidGiraffeHondaDEPRECATED @49;
    invalidGiraffeToyotaDEPRECATED @60;
    internetConnectivityNeededDEPRECATED @61;
    whitePandaUnsupportedDEPRECATED @81;
    commIssueWarningDEPRECATED @83;
    focusRecoverActiveDEPRECATED @86;
    neosUpdateRequiredDEPRECATED @88;
    modelLagWarningDEPRECATED @93;
    startupOneplusDEPRECATED @82;
    startupFuzzyFingerprintDEPRECATED @97;
    noTargetDEPRECATED @25;
    brakeUnavailableDEPRECATED @2;
    plannerErrorDEPRECATED @32;
    gpsMalfunctionDEPRECATED @94;
    roadCameraErrorDEPRECATED @100;
    driverCameraErrorDEPRECATED @101;
    wideRoadCameraErrorDEPRECATED @102;
    highCpuUsageDEPRECATED @105;
    startupNoFwDEPRECATED @104;
    lowSpeedLockoutDEPRECATED @31;
    lkasDisabledDEPRECATED @107;
    soundsUnavailableDEPRECATED @56;
  }
}

# ******* main car state @ 100hz *******
# all speeds in m/s

struct CarState {
  # CAN health
  canValid @26 :Bool;       # invalid counter/checksums
  canTimeout @40 :Bool;     # CAN bus dropped out
  canErrorCounter @48 :UInt32;

  # car speed
  vEgo @1 :Float32;            # best estimate of speed
  aEgo @16 :Float32;           # best estimate of aCAN cceleration
  vEgoRaw @17 :Float32;        # unfiltered speed from wheel speed sensors
  vEgoCluster @44 :Float32;    # best estimate of speed shown on car's instrument cluster, used for UI

  vCruise @53 :Float32;        # actual set speed
  vCruiseCluster @54 :Float32; # set speed to display in the UI

  yawRate @22 :Float32;     # best estimate of yaw rate
  standstill @18 :Bool;
  wheelSpeeds @2 :WheelSpeeds;

  # gas pedal, 0.0-1.0
  gas @3 :Float32;        # this is user pedal only
  gasPressed @4 :Bool;    # this is user pedal only

  engineRpm @46 :Float32;

  # brake pedal, 0.0-1.0
  brake @5 :Float32;      # this is user pedal only
  brakePressed @6 :Bool;  # this is user pedal only
  regenBraking @45 :Bool; # this is user pedal only
  parkingBrake @39 :Bool;
  brakeHoldActive @38 :Bool;

  # steering wheel
  steeringAngleDeg @7 :Float32;
  steeringAngleOffsetDeg @37 :Float32; # Offset betweens sensors in case there multiple
  steeringRateDeg @15 :Float32;
  steeringTorque @8 :Float32;      # TODO: standardize units
  steeringTorqueEps @27 :Float32;  # TODO: standardize units
  steeringPressed @9 :Bool;        # if the user is using the steering wheel
  steerFaultTemporary @35 :Bool;   # temporary EPS fault
  steerFaultPermanent @36 :Bool;   # permanent EPS fault
  invalidLkasSetting @55 :Bool;    # stock LKAS is incorrectly configured (i.e. on or off)
  stockAeb @30 :Bool;
  stockFcw @31 :Bool;
  espDisabled @32 :Bool;
  accFaulted @42 :Bool;
  carFaultedNonCritical @47 :Bool;  # some ECU is faulted, but car remains controllable
  espActive @51 :Bool;
  vehicleSensorsInvalid @52 :Bool;  # invalid steering angle readings, etc.
  lowSpeedAlert @56 :Bool;  # lost steering control due to a dynamic min steering speed

  # cruise state
  cruiseState @10 :CruiseState;

  # gear
  gearShifter @14 :GearShifter;

  # button presses
  buttonEvents @11 :List(ButtonEvent);
  buttonEnable @57 :Bool;  # user is requesting enable, usually one frame. set if pcmCruise=False
  leftBlinker @20 :Bool;
  rightBlinker @21 :Bool;
  genericToggle @23 :Bool;

  # lock info
  doorOpen @24 :Bool;
  seatbeltUnlatched @25 :Bool;

  # clutch (manual transmission only)
  clutchPressed @28 :Bool;

  # blindspot sensors
  leftBlindspot @33 :Bool; # Is there something blocking the left lane change
  rightBlindspot @34 :Bool; # Is there something blocking the right lane change

  fuelGauge @41 :Float32; # battery or fuel tank level from 0.0 to 1.0
  charging @43 :Bool;

  # process meta
  cumLagMs @50 :Float32;

  vCluRatio @58 :Float32;
  logCarrot @59 :Text;
  softHoldActive @60 :Int16;    #0: not active, 1: active ready, 2: activated
  activateCruise @61 :Int16;
  latEnabled @62 :Bool;
  pcmCruiseGap @63 :Int16;      #0: can't read, 1,2,3,4: gap setting
  speedLimit @64 :Float32;
  speedLimitDistance @65 :Float32;
  gearStep @66 :Int16;          
  tpms @67 : Tpms;
  useLaneLineSpeed @68 : Float32;
  leftLatDist @69 : Float32;  # distance to left lane line
  rightLatDist @70 : Float32; # distance to right lane line
  leftLongDist @71 : Float32; # distance to left lane line in the direction of travel
  rightLongDist @72 : Float32; # distance to right lane line in the direction of travel
  carrotCruise @73 : Int16;
  leftLaneLine @74 : Int16; # -1: no lane, 0: dashed, 1: solid, +10: white, +20: yellow, ex) 21: solid yellow
  rightLaneLine @75 : Int16; # -1: no lane, 0: dashed, 1: solid, +10: white, +20: yellow, ex) 21: solid yellow
  datetime @76 :UInt64; # timestamp in milliseconds since epoch

  struct Tpms {
    fl @0 :Float32;
    fr @1 :Float32;
    rl @2 :Float32;
    rr @3 :Float32;
  }

  struct WheelSpeeds {
    # optional wheel speeds
    fl @0 :Float32;
    fr @1 :Float32;
    rl @2 :Float32;
    rr @3 :Float32;
  }

  struct CruiseState {
    enabled @0 :Bool;
    speed @1 :Float32;
    speedCluster @6 :Float32;  # Set speed as shown on instrument cluster
    available @2 :Bool;
    speedOffset @3 :Float32;
    standstill @4 :Bool;
    nonAdaptive @5 :Bool;
    speedLimit @7 : Float32;
    lccButton @8 : Bool;
    epsAvailable @9 : Bool;
    epsActive @10 : Bool;
    lccCmdRaw @11 : Float32;
    lccCmdRawStatus @12 : UInt8;
    accCmdRaw @13 : Float32;
    accCmdRawStatus @14 : UInt8;
    accDistanceLevel @15 : UInt8;
    steerTorqueKf @16 : Float32;
    steerTakeover @17 : Bool;
    idbEPBActive @18 : Bool;
    leftLaneCoeff @19 : LaneCoeff;
    rightLaneCoeff @20 : LaneCoeff;
    centerLaneCoeff @21 : LaneCoeff;
    accDistance @22 : Float32;
    gearPos @23 : UInt8;
  }

  enum GearShifter {
    unknown @0;
    park @1;
    drive @2;
    neutral @3;
    reverse @4;
    sport @5;
    low @6;
    brake @7;
    eco @8;
    manumatic @9;
  }

  # send on change
  struct ButtonEvent {
    pressed @0 :Bool;
    type @1 :Type;

    enum Type {
      unknown @0;
      leftBlinker @1;
      rightBlinker @2;
      accelCruise @3;
      decelCruise @4;
      cancel @5;
      lkas @6;
      altButton2 @7;
      mainCruise @8;
      setCruise @9;
      resumeCruise @10;
      gapAdjustCruise @11;

      lfaButton @12;
      paddleLeft @13;
      paddleRight @14;
    }
  }

  # deprecated
  errorsDEPRECATED @0 :List(OnroadEventDEPRECATED.EventName);
  brakeLights @19 :Bool;
  steeringRateLimitedDEPRECATED @29 :Bool;
  canMonoTimesDEPRECATED @12: List(UInt64);
  canRcvTimeoutDEPRECATED @49 :Bool;
  eventsDEPRECATED @13 :List(OnroadEventDEPRECATED);
  aDCS8LDWState @77 : UInt8;              # LDW功能状态
  aDCS8LDWWarnState @78 : UInt8;          # LDW报警状态
  aDCS8ELKMode @79 : UInt8;               # ELK功能模式
  aDCS8LDPELKWarnState @80 : UInt8;       # LDPELK报警状态
  aDCS8LateralCtrHandsEyesOffWarning @81 : UInt8;  # Hands-off Warning Display
  aDCS8MissingExitAlert @82 : UInt8;      # 漏驶出提醒
  aDCS8LKSSetspeed @83 : UInt8;           # LKA激活速度反馈(km/h)
  aDCS8ACCState @84 : UInt8;              # ACC状态
  aDCS8LateralCtrtakeover @85 : UInt8;    # 驾驶员接管请求
  aDAS8LateralCtrHandOffReleasewarning @86 : UInt8;  # HandOffReleasewarning
  aDCS8LDPELKtakeoverWarningstate @87 : UInt8;  # LDPELK接管报警状态
  aDCS8LongitudCtrlSetSpeed @88 : UInt8;  # 设定速度(km/h)
  aDCS8NNPScenarios @89 : UInt8;         # NNP所有场景显示提醒
  aDCS8LongitudCtrlTakeOverReq @90 : UInt8;  # ADAS纵向控制接管请求
  aDCS8LongitudCtrlSetDistance @91 : UInt8;  # 设定时距
  aDCS8LongitudCtrlTargetValidity @92 : UInt8;  # 是否有目标
  aDCS8ACCSystemFaultStatus @93 : UInt8;  # ACC系统健康
  aDCS8AEBSystemFaultStatus @94 : UInt8; # AEB状态
  aDCS8AEBSystemStatus @95 : UInt8;      # AEB On/Off状态
  aDCS8FCWSystemFaultStatus @96 : UInt8;  # FCW系统故障
  aDCS8FCWStatus @97 : UInt8;             # FCW报警状态
  aDCS8FCWSensitiveLevel @98 : UInt8;     # FCW灵敏度反馈
  aDCS8FCWState @99 : UInt8;             # FCW开关状态反馈
  aDCS8FCTAState @100 : UInt8;           # FCTA开关状态反馈
  aDCS8AILampMode @101 : UInt8;           # AI灯语显示需求
  aDCS8CDCSCertificateState2 @102 : UInt8;  # PKI证书状态(行车)
  aDCS8FCTASystemFaultStatus @103 : UInt8;  # FCTA故障状态
  aDCS8FCTAWarnObjType @104 : UInt8;      # FCTA报警类型
  aDCS8FCTARightActiveSt @105 : UInt8;    # FCTA右报警状态
  aDCS8FCTALeftActiveSt @106 : UInt8;     # FCTA左报警状态
  aDCS8RCTASystemFaultStatus @107 : UInt8;  # RCTA故障状态
  aDCS8RCTARightWarnSt @108 : UInt8;      # RCTA右报警状态
  aDCS8RCTALeftWarnSt @109 : UInt8;       # RCTA左报警状态
  aDCS8RCTAState @110 : UInt8;           # RCTA开关状态反馈
  aDCS8DOWState @111 : UInt8;            # DOW开关状态反馈
  aDCS8RCWSystemFaultStatus @112 : UInt8;  # RCW故障状态
  aDCS8RCWWarnState @113 : UInt8;        # RCW报警状态
  aDCS8RCWState @114 : UInt8;            # RCW开关状态反馈
  aDCS8ADASIHBCStat @115 : UInt8;        # IHBC System Option Information
  aDCS8DOWSystemFaultStatus @116 : UInt8;  # DOW故障状态
  aDCS8DOWRightWarnState @117 : UInt8;    # DOW Right报警状态
  aDCS8DOWLeftWarnState @118 : UInt8;     # DOW Left报警状态
  aDCS8LCAState @119 : UInt8;             # LCA开关状态反馈
  aDCS8HornReq @120 : UInt8;              # 请求喇叭响(行车)
  aDCS8DoorUnlock @121 : UInt8;           # ADCS解锁车门指令
  aDCS8ADASHazardLampReq @122 : UInt8;   # RCW触发二级报警后请求报警灯双闪
  aDCS8LKAActvSts @123 : UInt8;           # 车道偏离辅助设置反馈
  aDCS8LCALeftWarnSt @124 : UInt8;        # LCA（BSD）左报警
  aDCS8LCARightWarnSt @125 : UInt8;       # LCA（BSD）右报警
  aDCS8ACCOnOffState @126 : UInt8;        # ADCS巡航开关信号反馈
  aDCS8TSRSpeedSign @127 : UInt8;        # TSR限速标志
  aDCS8TSRState @128 : UInt8;             # TSR开关状态反馈
  aDCS8LCASystemFaultStatus @129 : UInt8; # LCA故障状态
  aDCS8TSRForbiddenSign @130 : UInt8;    # TSR禁止标志
  aDCS8NNPSOAAudioplay @131 : UInt8;     # 障碍避让语音提醒
  aDCS8TSRSLFStatefeedback @132 : UInt8; # 智能限速开关
  aDCS8TSRSpeedWarnState @133 : UInt8;   # TSR限速报警
  aDCS8TSRSystemFaultStatus @134 : UInt8;  # TSR故障状态
  aDCS8TSRStrLightColor @135 : UInt8;    # TSR直行信号灯状态
  aDCS8TSRRightLightColor @136 : UInt8;  # TSR右转信号灯状态
  aDCS8TSRLeftLightColor @137 : UInt8;   # TSR左转信号灯状态
  aDCS8VoiceNotifFrequencyMode @138 : UInt8;  # 导航播报模式反馈
  aDCS8NPilotSystemFaultStatus @139 : UInt8;  # N-Pilot故障状态
  aDCS8NPilotSysState @140 : UInt8;      # N-pilot System State
  aDCS8NNPAutoOnOffSet @141 : UInt8;     # NNP自动开启开关
  aDCS8NNPSystemFaultStatus @142 : UInt8;  # NNP故障状态
  aDCS8NNPSysState @143 : UInt8;          # NNP系统状态
  aDCS8DrvOffAlertState @144 : UInt8;     # 起步提醒状态
  aDCS8DrvOffAlertSwitch @145 : UInt8;    # 起步提醒开关反馈
  aDCS8DrvOffAlertSystemFaultStatus @146 : UInt8;  # 起步提醒系统故障状态
  aDCS8Lanechangeinfor @147 : UInt8;      # Lane change提醒
  aDCS8DCLCSysState @148 : UInt8;         # DCLC开关状态
  aDCS8LaneChangeSystemFaultStatus @149 : UInt8;  # 变道功能故障
  aDCS8LaneChangeWarning @150 : UInt8;    # 变道危险报警（仪表显示）
  aDCS8ADASDriveOffPossilbe @151 : UInt8;  # 前车起步提醒
  aDCS8SRRFLFail @152 : UInt8;          # 角雷达故障（FL）
  aDCS8FRSFail @153 : UInt8;             # 前雷达故障
  aDCS8SRRRLFail @154 : UInt8;          # 角雷达故障（RL）
  aDCS8DriveOffinhibitionObjType @155 : UInt8;  # 起步抑制的目标类型
  aDCS8SVCRLFail @156 : UInt8;          # 侧视摄像头故障（RL）
  aDCS8SVCFLFail @157 : UInt8;          # 侧视摄像头故障（FL）
  aDCS8SRRRRFail @158 : UInt8;          # 角雷达故障（RR）
  aDCS8SRRFRFail @159 : UInt8;          # 角雷达故障（FR）
  aDCS8TSROverspeedOnOffSet @160 : UInt8;  # 超速报警开关
  aDCS8RVCFail @161 : UInt8;             # 后视摄像头故障
  aDCS8VoiceMode @162 : UInt8;            # 语音播报模式
  aDCS8ALCMode @163 : UInt8;             # 自动变道设置反馈
  aDCS8NNPState @164 : UInt8;            # NNP总开关状态反馈
  aDCS8FVC120Fail @165 : UInt8;         # 120°前视摄像头故障
  aDCS8Lanechangedirection @166 : UInt8;  # 变道方向提示
  aDCS8ADSDrivingMode @167 : UInt8;      # 自动驾驶风格选项设置反馈
  aDCS8FVC30Fail @168 : UInt8;          # 30°前视摄像头故障
  aDCS8SVCRRFail @169 : UInt8;          # 侧视摄像头故障（RR）
  aDCS8SVCFRFail @170 : UInt8;          # 侧视摄像头故障（FR）
  aDCS8NNPMRMStatus @171 : UInt8;       # NNP_MRM（靠边停车）报警
  aDCS8NpilotOverrideState @172 : UInt8; # NPilot_功能暂停
  aDCS8SystemFault @173 : UInt8;          # ADAS系统故障指示（行车）
  aDCS8LeftLidarFault @174 : UInt8;       # 左激光雷达故障
  aDCS8RightlidarFault @175 : UInt8;      # 右激光雷达故障
  aDCS8NNPSpeedLimit @176 : UInt8;       # 规控选取的限速值
  aDCS8TSRLimitOverspeedSet @177 : UInt8;  # TSR超速报警设定
  aDCS8FLCLDWLKAAidOnOffFbk @178 : UInt8;  # ELKS（LDW+LKA）紧急车道保持系统设置反馈
  aDCS8DOWVoiceWarnSt @179 : UInt8;       # DOW声音报警与视觉报警解耦
  aDCS8PilotWorkMod @180 : UInt8;        # Pilot工作模式信号
  aDCS8HandShakeSts @181 : UInt8;         # 脱手状态信号
  aDCS8DCLCSubStatus @182 : UInt8;       # DCLC变道状态机信号
  aDCS8DCLCSystemSts @183 : UInt8;       # DCLC系统状态
  aDCS8DCLCAutChgLane @184 : UInt8;      # DCLC变道执行状态
  aDCS8HandsOffWarning @185 : UInt8;      # 脱手警告

  struct LaneCoeff {
    c0 @0 : Float32;
    c1 @1 : Float32;
    c2 @2 : Float32;
    c3 @3 : Float32;
    nonAdaptive @4 : Bool;
  }
}

# ******* radar state @ 20hz *******

struct RadarData @0x888ad6581cf0aacb {
  errors @3 :Error;
  points @1 :List(RadarPoint);

  struct Error {
    canError @0 :Bool;
    radarFault @1 :Bool;
    wrongConfig @2 :Bool;
    radarUnavailableTemporary @3 :Bool;  # radar data is temporarily unavailable due to conditions the car sets
  }

  # similar to LiveTracks
  # is one timestamp valid for all? I think so
  struct RadarPoint {
    trackId @0 :UInt64;  # no trackId reuse

    # these 3 are the minimum required
    dRel @1 :Float32; # m from the front bumper of the car
    yRel @2 :Float32; # m
    vRel @3 :Float32; # m/s

    # these are optional and valid if they are not NaN
    aRel @4 :Float32; # m/s^2
    yvRel @5 :Float32; # m/s

    # some radars flag measurements VS estimates
    measured @6 :Bool;

    vLead @7 :Float32; # m/s
    aLead @8 :Float32; # m/s^2
    jLead @9 :Float32; # m/s^3
    typeclass @10 : UInt8;
  }

  enum ErrorDEPRECATED {
    canError @0;
    fault @1;
    wrongConfig @2;
  }

  # deprecated
  canMonoTimesDEPRECATED @2 :List(UInt64);
  errorsDEPRECATED @0 :List(ErrorDEPRECATED);
}

# ******* car controls @ 100hz *******

struct CarControl {
  # must be true for any actuator commands to work
  enabled @0 :Bool;
  latActive @11: Bool;
  longActive @12: Bool;

  # Final actuator commands
  actuators @6 :Actuators;

  # Blinker controls
  leftBlinker @15: Bool;
  rightBlinker @16: Bool;

  orientationNED @13 :List(Float32);
  angularVelocity @14 :List(Float32);
  currentCurvature @17 :Float32;  # From vehicle model

  cruiseControl @4 :CruiseControl;
  hudControl @5 :HUDControl;

  struct Actuators {
    # lateral commands, mutually exclusive
    torque @2: Float32;  # [0.0, 1.0]
    steeringAngleDeg @3: Float32;
    curvature @7: Float32;

    # longitudinal commands
    accel @4: Float32;  # m/s^2
    longControlState @5: LongControlState;

    # these are only for logging the actual values sent to the car over CAN
    gas @0: Float32;   # [0.0, 1.0]
    brake @1: Float32; # [0.0, 1.0]
    torqueOutputCan @8: Float32;   # value sent over can to the car
    speed @6: Float32;  # m/s

    jerk @9: Float32;  # m/s^3
    aTarget @10: Float32;  # m/s^2

    enum LongControlState @0xe40f3a917d908282{
      off @0;
      pid @1;
      stopping @2;
      starting @3;
    }
    yStd @11 : Float32;
  }

  struct CruiseControl {
    cancel @0: Bool;
    resume @1: Bool;
    override @4: Bool;
    speedOverrideDEPRECATED @2: Float32;
    accelOverrideDEPRECATED @3: Float32;
  }

  struct HUDControl {
    speedVisible @0: Bool;
    setSpeed @1: Float32;
    lanesVisible @2: Bool;
    leadVisible @3: Bool;
    visualAlert @4: VisualAlert;
    rightLaneVisible @6: Bool;
    leftLaneVisible @7: Bool;
    rightLaneDepart @8: Bool;
    leftLaneDepart @9: Bool;
    leadDistanceBars @10: Int8;  # 1-3: 1 is closest, 3 is farthest. some ports may utilize 2-4 bars instead

    activeCarrot @11: Int16;
    leadDistance @12: Float32;
    leadRelSpeed @13: Float32;
    leadDPath @14: Float32;
    leadRadar @15: Int16;
    modelDesire @16: Int16;
    atcDistance @17: Float32;

    # not used with the dash, TODO: separate structs for dash UI and device UI
    audibleAlert @5: AudibleAlert;

    enum VisualAlert {
      # these are the choices from the Honda
      # map as good as you can for your car
      none @0;
      fcw @1;
      steerRequired @2;
      brakePressed @3;
      wrongGear @4;
      seatbeltUnbuckled @5;
      speedTooHigh @6;
      ldw @7;
    }

    enum AudibleAlert {
      none @0;

      engage @1;
      disengage @2;
      refuse @3;

      warningSoft @4;
      warningImmediate @5;

      prompt @6;
      promptRepeat @7;
      promptDistracted @8;

      longEngaged @10;
      longDisengaged @11;
      trafficSignGreen @12;
      trafficSignChanged @13;
      laneChange @14;
      stopping @15;
      autoHold @16;
      engage2 @17;
      disengage2 @18;
      trafficError @19;
      bsdWarning @20;
      speedDown @21;
      stopStop @22;
      audioTurn @9;
      reverseGear @23;
      audio1 @24;
      audio2 @25;
      audio3 @26;
      audio4 @27;
      audio5 @28;
      audio6 @29;
      audio7 @30;
      audio8 @31;
      audio9 @32;
      audio10 @33;

      nnff @34;
    }
    leadLeftDist @18 : Float32;
    leadRightDist @19 : Float32;
    leadLeftLat @20 : Float32;
    leadRightLat @21 : Float32;
    leadLeftDist2 @22 : Float32;
    leadRightDist2 @23 : Float32;
    leadLeftLat2 @24 : Float32;
    leadRightLat2 @25 : Float32;
    yjsteerc @26 : Int8;  #增加自定义角度控制
    yjhighbeam @27 : Int8;  #增加一键爆闪控制
    yjlccnnpico @28 : Int8;  #增加lccnnp图标控制
    yjminLongV @29 : Int8;  #增加原车最低速度控制
    yjminLongD @30 : Int8;  #增加原车最低距离控制
    yjautoAccResume @31 : Int8;  #增加自动恢复ACC控制
    yjlanestate @32 : Int8;  #增加变道状态机
    yjlanedirt @33 : Int8;  #增加变道方向
    yjhighbeamv @34 : Int8;  #增加一键爆闪次数
    yjminleadV @35 : Int8;  #增加原车前车速度控制
    yjminLongAg @36 : Int8;  #增加原车控制方向条件
    yjleadaego @37 : Int8;  #增加前车加速度
    yjcrashswitch @38 : Int8;  #增加防碰撞恢复acc
    yjautoAccResumev @39 : Int8;  #增加自动恢复ACC控制车速
    yjcruiseTarget @40 : Float32;  #增加车速long移动展示
    yjcontrollervalue @41 : Float32;  #增加人机共驾控制系数
    yjminLongVWide @42 : UInt16;
    yjminleadVWide @43 : UInt16;
    yjminLongAgWide @44 : UInt16;
    yjminLongDWide @45 : UInt16;
    yjLongThresholdsVersion @46 : UInt8;  # 0: legacy, 1: wide values valid, 255: invalid input
    yjAutoResumeInputValid @47 : Bool;
    yjAutoResumeInputMonoTime @48 : UInt64;
  }

  gasDEPRECATED @1 :Float32;
  brakeDEPRECATED @2 :Float32;
  steeringTorqueDEPRECATED @3 :Float32;
  activeDEPRECATED @7 :Bool;
  rollDEPRECATED @8 :Float32;
  pitchDEPRECATED @9 :Float32;
  actuatorsOutputDEPRECATED @10 :Actuators;
}

struct CarOutput {
  # Any car specific rate limits or quirks applied by
  # the CarController are reflected in actuatorsOutput
  # and matches what is sent to the car
  actuatorsOutput @0 :CarControl.Actuators;
}

# ****** car param ******

struct CarParams {
  brand @0 :Text;  # Designates which group a platform falls under. Each folder in opendbc/car is assigned one brand string
  carFingerprint @1 :Text;
  fuzzyFingerprint @55 :Bool;

  notCar @66 :Bool;  # flag for non-car robotics platforms

  pcmCruise @3 :Bool;        # is openpilot's state tied to the PCM's cruise state?
  enableDsu @5 :Bool;        # driving support unit
  enableBsm @56 :Bool;       # blind spot monitoring
  flags @64 :UInt32;         # flags for car specific quirks
  alphaLongitudinalAvailable @71 :Bool;
  extFlags @78 :UInt32;     # carrot ext car flags

  minEnableSpeed @7 :Float32;
  minSteerSpeed @8 :Float32;
  steerAtStandstill @77 :Bool;  # is steering available at standstill? just check if it faults
  safetyConfigs @62 :List(SafetyConfig);
  alternativeExperience @65 :Int16;      # panda flag for features like no disengage on gas

  # Car docs fields, not used for control
  maxLateralAccel @68 :Float32;
  autoResumeSng @69 :Bool;               # describes whether car can resume from a stop automatically

  # things about the car in the manual
  mass @17 :Float32;            # [kg] curb weight: all fluids no cargo
  wheelbase @18 :Float32;       # [m] distance from rear axle to front axle
  centerToFront @19 :Float32;   # [m] distance from center of mass to front axle
  steerRatio @20 :Float32;      # [] ratio of steering wheel angle to front wheel angle
  steerRatioRear @21 :Float32;  # [] ratio of steering wheel angle to rear wheel angle (usually 0)

  # things we can derive
  rotationalInertia @22 :Float32;    # [kg*m2] body rotational inertia
  tireStiffnessFactor @72 :Float32;  # scaling factor used in calculating tireStiffness[Front,Rear]
  tireStiffnessFront @23 :Float32;   # [N/rad] front tire coeff of stiff
  tireStiffnessRear @24 :Float32;    # [N/rad] rear tire coeff of stiff

  longitudinalTuning @25 :LongitudinalPIDTuning;
  lateralParams @48 :LateralParams;
  lateralTuning :union {
    pid @26 :LateralPIDTuning;
    indiDEPRECATED @27 :LateralINDITuning;
    lqrDEPRECATED @40 :LateralLQRTuning;
    torque @67 :LateralTorqueTuning;
  }

  steerLimitAlert @28 :Bool;
  steerLimitTimer @47 :Float32;  # time before steerLimitAlert is issued

  vEgoStopping @29 :Float32; # Speed at which the car goes into stopping state
  vEgoStarting @59 :Float32; # Speed at which the car goes into starting state
  steerControlType @34 :SteerControlType;
  radarUnavailable @35 :Bool; # True when radar objects aren't visible on CAN or aren't parsed out
  stopAccel @60 :Float32; # Required acceleration to keep vehicle stationary
  stoppingDecelRate @52 :Float32; # m/s^2/s while trying to stop
  startAccel @32 :Float32; # Required acceleration to get car moving
  startingState @70 :Bool; # Does this car make use of special starting state

  steerActuatorDelay @36 :Float32; # Steering wheel actuator delay in seconds
  longitudinalActuatorDelay @58 :Float32; # Gas/Brake actuator delay in seconds
  openpilotLongitudinalControl @37 :Bool; # is openpilot doing the longitudinal control?
  carVin @38 :Text; # VIN number queried during fingerprinting
  dashcamOnly @41: Bool;
  passive @73: Bool;   # is openpilot in control?
  transmissionType @43 :TransmissionType;
  carFw @44 :List(CarFw);

  radarDelay @74 :Float32;
  fingerprintSource @49: FingerprintSource;
  networkLocation @50 :NetworkLocation;  # Where Panda/C2 is integrated into the car's CAN network

  wheelSpeedFactor @63 :Float32; # Multiplier on wheels speeds to computer actual speeds

  secOcRequired @75 :Bool;  # Car requires SecOC message authentication to operate
  secOcKeyAvailable @76 :Bool;  # Stored SecOC key loaded from params

  struct SafetyConfig {
    safetyModel @0 :SafetyModel;
    safetyParam @3 :UInt16;
    safetyParamDEPRECATED @1 :Int16;
    safetyParam2DEPRECATED @2 :UInt32;
  }

  struct LateralParams {
    torqueBP @0 :List(Int32);
    torqueV @1 :List(Int32);
  }

  struct LateralPIDTuning {
    kpBP @0 :List(Float32);
    kpV @1 :List(Float32);
    kiBP @2 :List(Float32);
    kiV @3 :List(Float32);
    kf @4 :Float32;
  }

  struct LateralTorqueTuning {
    useSteeringAngle @0 :Bool;
    kp @1 :Float32;
    ki @2 :Float32;
    friction @3 :Float32;
    kf @4 :Float32;
    steeringAngleDeadzoneDeg @5 :Float32;
    latAccelFactor @6 :Float32;
    latAccelOffset @7 :Float32;
  }

  struct LongitudinalPIDTuning {
    kpBP @0 :List(Float32);
    kpV @1 :List(Float32);
    kiBP @2 :List(Float32);
    kiV @3 :List(Float32);
    kf @6 :Float32;
    deadzoneBPDEPRECATED @4 :List(Float32);
    deadzoneVDEPRECATED @5 :List(Float32);
  }

  struct LateralINDITuning {
    outerLoopGainBP @4 :List(Float32);
    outerLoopGainV @5 :List(Float32);
    innerLoopGainBP @6 :List(Float32);
    innerLoopGainV @7 :List(Float32);
    timeConstantBP @8 :List(Float32);
    timeConstantV @9 :List(Float32);
    actuatorEffectivenessBP @10 :List(Float32);
    actuatorEffectivenessV @11 :List(Float32);

    outerLoopGainDEPRECATED @0 :Float32;
    innerLoopGainDEPRECATED @1 :Float32;
    timeConstantDEPRECATED @2 :Float32;
    actuatorEffectivenessDEPRECATED @3 :Float32;
  }

  struct LateralLQRTuning {
    scale @0 :Float32;
    ki @1 :Float32;
    dcGain @2 :Float32;

    # State space system
    a @3 :List(Float32);
    b @4 :List(Float32);
    c @5 :List(Float32);

    k @6 :List(Float32);  # LQR gain
    l @7 :List(Float32);  # Kalman gain
  }

  enum SafetyModel {
    silent @0;
    hondaNidec @1;
    toyota @2;
    elm327 @3;
    gm @4;
    hondaBoschGiraffe @5;
    ford @6;
    cadillac @7;
    hyundai @8;
    chrysler @9;
    tesla @10;
    subaru @11;
    gmPassive @12;
    mazda @13;
    nissan @14;
    volkswagen @15;
    toyotaIpas @16;
    allOutput @17;
    gmAscm @18;
    noOutput @19;  # like silent but without silent CAN TXs
    hondaBosch @20;
    volkswagenPq @21;
    subaruPreglobal @22;  # pre-Global platform
    hyundaiLegacy @23;
    hyundaiCommunity @24;
    volkswagenMlb @25;
    hongqi @26;
    body @27;
    hyundaiCanfd @28;
    volkswagenMqbEvo @29;
    chryslerCusw @30;
    psa @31;
    fcaGiorgio @32;
    rivian @33;
    volkswagenMeb @34;
    neta @35;
  }

  enum SteerControlType {
    torque @0;
    angle @1;

    curvatureDEPRECATED @2;
  }

  enum TransmissionType {
    unknown @0;
    automatic @1;  # Traditional auto, including DSG
    manual @2;  # True "stick shift" only
    direct @3;  # Electric vehicle or other direct drive
    cvt @4;
  }

  struct CarFw {
    ecu @0 :Ecu;
    fwVersion @1 :Data;
    address @2 :UInt32;
    subAddress @3 :UInt8;
    responseAddress @4 :UInt32;
    request @5 :List(Data);
    brand @6 :Text;
    bus @7 :UInt8;
    logging @8 :Bool;
    obdMultiplexing @9 :Bool;
  }

  enum Ecu {
    eps @0;
    abs @1;
    fwdRadar @2;
    fwdCamera @3;
    engine @4;
    unknown @5;
    transmission @8; # Transmission Control Module
    hybrid @18; # hybrid control unit, e.g. Chrysler's HCP, Honda's IMA Control Unit, Toyota's hybrid control computer
    srs @9; # airbag
    gateway @10; # can gateway
    hud @11; # heads up display
    combinationMeter @12; # instrument cluster
    electricBrakeBooster @15;
    shiftByWire @16;
    adas @19;
    cornerRadar @21;
    hvac @20;
    parkingAdas @7;  # parking assist system ECU, e.g. Toyota's IPAS, Hyundai's RSPA, etc.
    epb @22;  # electronic parking brake
    telematics @23;
    body @24;  # body control module

    # Toyota only
    dsu @6;

    # Honda only
    vsa @13; # Vehicle Stability Assist
    programmedFuelInjection @14;

    debug @17;
  }

  enum FingerprintSource {
    can @0;
    fw @1;
    fixed @2;
  }

  enum NetworkLocation {
    fwdCamera @0;  # Standard/default integration at LKAS camera
    gateway @1;    # Integration at vehicle's CAN gateway
  }

  enableGasInterceptorDEPRECATED @2 :Bool;
  enableCameraDEPRECATED @4 :Bool;
  enableApgsDEPRECATED @6 :Bool;
  steerRateCostDEPRECATED @33 :Float32;
  isPandaBlackDEPRECATED @39 :Bool;
  hasStockCameraDEPRECATED @57 :Bool;
  safetyParamDEPRECATED @10 :Int16;
  safetyModelDEPRECATED @9 :SafetyModel;
  safetyModelPassiveDEPRECATED @42 :SafetyModel = silent;
  minSpeedCanDEPRECATED @51 :Float32;
  communityFeatureDEPRECATED @46: Bool;
  startingAccelRateDEPRECATED @53 :Float32;
  steerMaxBPDEPRECATED @11 :List(Float32);
  steerMaxVDEPRECATED @12 :List(Float32);
  gasMaxBPDEPRECATED @13 :List(Float32);
  gasMaxVDEPRECATED @14 :List(Float32);
  brakeMaxBPDEPRECATED @15 :List(Float32);
  brakeMaxVDEPRECATED @16 :List(Float32);
  directAccelControlDEPRECATED @30 :Bool;
  maxSteeringAngleDegDEPRECATED @54 :Float32;
  longitudinalActuatorDelayLowerBoundDEPRECATED @61 :Float32;
  stoppingControlDEPRECATED @31 :Bool; # Does the car allow full control even at lows speeds when stopping
  radarTimeStep @45: Float32;  # time delta between radar updates, 20Hz is very standard
  spFlags @79 : UInt32;       # flags for car specific quirks in sunnypilot
}
