"""Calibrated modelV2 overlay for selfdrive.carrot.web_projection.

Schema: {frameId, path: [[u,v],...], lanes: [{prob,points}], edges?: [{prob,points}]}.
Coordinates are full fcam image pixels / (config.width, config.height), origin
upper-left, u right, v down; offscreen values remain unclamped for canvas clipping.
Source: modeld.py camera selection, ui.cc VIEW_FROM_DEVICE * device_from_calib,
and qt/onroad/model.cc mapLineToPolygon: calib axes forward/right/down; add live
calibration height to position.z BEFORE rotation, never to lane/edge z. Replay's
1.22m is a fixed approximation of this height. Path is a +/-0.5m yellow ribbon;
color is frontend-owned. No camera, calibration or geometry fallback is used.
"""
import time

import numpy as np

from openpilot.common.transformations.camera import DEVICE_CAMERAS, get_view_frame_from_calib_frame


def build_model_overlay(sm):
  """Return the exact overlay schema, or None (JSON null) for unusable data."""
  try:
    services = ("modelV2", "liveCalibration", "roadCameraState", "deviceState")
    # Native UI retains calibrated extrinsics: calibration.valid is transient upstream input health.
    if not all(sm.alive[s] and (s == "liveCalibration" or sm.valid[s]) for s in services):
      return None
    age = time.monotonic() - float(sm.recv_time["modelV2"])
    if not np.isfinite(age) or not 0 <= age <= 0.5:
      return None
    model, calibration, road, device = (sm[s] for s in services)
    rpy = np.asarray(calibration.rpyCalib, dtype=float)
    height = np.asarray(calibration.height, dtype=float)
    if (str(calibration.calStatus) != "calibrated" or rpy.shape != (3,)
        or not np.isfinite(rpy).all() or height.shape != (1,)
        or not np.isfinite(height).all() or height[0] <= 0):
      return None
    config = DEVICE_CAMERAS[(str(device.deviceType), str(road.sensor))].fcam
    size = np.asarray((config.width, config.height), dtype=float)
    intrinsics = np.asarray(config.intrinsics, dtype=float)
    if (not np.isfinite(size).all() or (size <= 0).any()
        or not np.isfinite(config.focal_length) or config.focal_length <= 0
        or intrinsics.shape != (3, 3) or not np.isfinite(intrinsics).all()):
      return None
    rotation = get_view_frame_from_calib_frame(*rpy, 0.0)[:, :3]

    def project(line, half_width=0.0, z_offset=0.0):
      xyz = np.column_stack((line.x, line.y, line.z)).astype(float)
      if xyz.ndim != 2 or xyz.shape[1] != 3 or len(xyz) < 2:
        raise ValueError("Missing XYZ samples")
      offsets = (-half_width, half_width) if half_width else (0.0,)
      with np.errstate(invalid="ignore", over="ignore", divide="ignore"):
        view = np.stack([xyz + (0.0, side, z_offset) for side in offsets]) @ rotation.T
        finite = np.isfinite(view).all(axis=(0, 2))
        if finite.sum() * 2 < len(xyz):
          return []
        indices = np.flatnonzero(finite & (view[:, :, 2] > 0.1).all(axis=0))
        # Keep one contiguous run: never connect across invalid samples or the near plane.
        runs = np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1)
        keep = max(runs, key=len)
        if len(keep) < 2:
          return []
        pixels = view[:, keep] @ intrinsics.T
        uv = pixels[:, :, :2] / pixels[:, :, 2:3] / size
      if not np.isfinite(uv).all():
        raise ValueError("Nonfinite image points")
      points = np.concatenate((uv[0], uv[1, ::-1])) if half_width else uv[0]
      return points.tolist()

    def lines_with_probs(lines, probs):
      if len(lines) != len(probs):
        raise ValueError("Missing probabilities")
      result = []
      for line, prob in zip(lines, probs):
        prob = float(prob)
        if not np.isfinite(prob) or not 0 <= prob <= 1:
          raise ValueError("Invalid probability")
        result.append({"prob": prob, "points": project(line)})
      return result

    if not len(model.laneLines):
      return None
    result = {"frameId": int(model.frameId),
              "path": project(model.position, 0.5, float(height[0])),
              "lanes": lines_with_probs(model.laneLines, model.laneLineProbs)}
    edges = getattr(model, "roadEdges", ()) or ()
    if len(edges):
      result["edges"] = []
      for edge, std in zip(edges, getattr(model, "roadEdgeStds", ()) or ()):
        try:
          std = float(std)
          if np.isfinite(std) and std >= 0:
            result["edges"].extend(lines_with_probs((edge,), (max(1.0 - std, 0.0),)))
        except (AttributeError, IndexError, TypeError, ValueError, OverflowError):
          continue
    return result
  except (AttributeError, KeyError, IndexError, TypeError, ValueError, OverflowError):
    return None
