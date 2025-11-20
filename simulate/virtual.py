# Congestion Propagation Graph（CPA）Method
# Emergency traffic assistance (ETA)

import argparse
import math
import logging
import yaml
from collections import deque

import logging
import json
import math
import os
import traci
from sumolib.net import readNet

import queue
import threading
import time
import numpy as np

from query_llm import build_query_message_for_decision, ollama_query, extract_decision_json, build_query_message_for_CPA, build_query_message_for_SAT, generate
import MQTT.subscriber as mqttSUB
import MQTT.publisher as mqttPUB

from dataset_validation import validate_signal_decision

with open("../config.yaml", "r") as f:
    config = yaml.safe_load(f)

# setting
simulate_map = "map_hospital"
# simulate_map = "map_zhubei_small"
GREENSHIELDS = True # 是否需要用 Greenshields 模型計算車道佔用率

"""
MQTT Setting
"""
SIMULATE_ON_MQTT = True
COMPENSATION = False
BROKER_HOST = config["MQTT_BROKER"]["IP"]
BROKER_PORT = config["MQTT_BROKER"]["port"]
TOPIC_FRAME = "ETA-LLM/frame"
TOPIC_CONTROL = "ETA-LLM/control"
frame_q = queue.Queue(maxsize=100)
pub_q = queue.Queue(maxsize=100)
car_set = set()
last_time = -1

model_name = "openai/gpt-oss-20b"
# model_name = "llama-3.3-70b-versatile"
# model_name = "gemma-3-27b-it"
# model_name = "gemma-3-4b-it"
# model_name = "qwen3-4b"
# model_name = "inference"
# model_name = "None"

parser = argparse.ArgumentParser()
parser.add_argument("--map", default=simulate_map, help="Map name to simulate")
args = parser.parse_args()
simulate_map = args.map
# net_xml = "map_grid4x4/map.net.xml"
net_xml = f"{simulate_map}/map.net.xml"
# net_xml = "map_zhubei/map.net.xml"
# net_xml = f"{simulate_map}/map.net.xml"

sumoBinary = "sumo-gui"
# sumoBinary = "sumo"
sumoCmd = [sumoBinary, "-c", f"{simulate_map}/osm.sumocfg", "--step-length", "1", "--no-warnings", "true"]

# emg_type = "vehicle.lincoln.mkz_2017"
emg_type = "emergency"

os.makedirs("logger", exist_ok=True)
ith = 1
for fn in os.listdir("logger"):
    fn_split, _ = os.path.splitext(fn)
    try:
        if simulate_map in fn_split and int(fn_split.split("_")[-1]) >= ith:
            ith = int(fn_split.split("_")[-1]) + 1
    except:
            ith = 1
    finally:
        continue
    
log_file_path = os.path.join("logger", f'{simulate_map}_{ith}.log')
logging.basicConfig(
    filename = log_file_path,
    filemode = 'w',
    level=logging.DEBUG,
    format='%(asctime)s,%(msecs)03d [%(levelname)s] %(name)s: %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logging.info("Logging started.")
logging.info(f"Model Name: {model_name}")
logging.info(f"Simulation Map: {simulate_map}")
logging.info(f"MQTT Simulation: {SIMULATE_ON_MQTT}, Compensation: {COMPENSATION}")

# llm_switch = True
tls_control = {}

class SIMULATE_RECORD:
    def __init__(self):
        self.ambulances_count = 0
        self.emg_travel_time = {}
        self.emg_depart_time = {}
        self.emg_waiting_time = {}
        self.emg_last_speed = {}
        self.emg_last_moving_time = {}
        self.emg_last_query_time = {}
        self.emg_last_query_info = {}
        self.emg_last_query_cpa_time = {}
        self.emg_last_query_cpa_info = {}
        
        self.veh_count = 0
        self.vehs = {}
        self.veh_total_waiting_time = 0.0
        self.veh_avg_waiting_time = 0.0
        
        self.query_times = 0
        self.avg_query_time = 0.0
        self.parse_failed_count = 0
        self.validate_failed_count = 0
        self.intersection_decision_count = 0
        
        self.total_simulate_time = 0
        
    def calculate_average_waiting_time(self):
        self.veh_total_waiting_time = sum(self.vehs.values())
        # print("waiting time for each veh : ", self.vehs.values())
        # print("vehicle's total waiting time : ", self.veh_total_waiting_time)
        self.veh_avg_waiting_time = self.veh_total_waiting_time / self.veh_count
    
    def print_simulate_info(self):
        logging.info("=============== Simulation Result ===============")
        logging.info("Model Name:" + model_name)
        logging.info(f"Number of ambulances : {self.ambulances_count}")
        for idx, tvl_time in self.emg_travel_time.items():
            logging.info(f"ambulance id : {idx}")
            logging.info(f"travel time : {tvl_time}")
            logging.info(f"waiting time : {self.emg_waiting_time[idx]}")
            logging.info("")
        
        logging.info(f"Number of vehicles : {self.veh_count}")
        logging.info(f"Vehicle's total waiting time : {self.veh_total_waiting_time}")
        logging.info(f"Avg waiting time : {self.veh_avg_waiting_time}")
        logging.info("")
        logging.info(f"Total Simulate time : {self.total_simulate_time}")
        
        logging.info("")
        # logging.info(f"Total Query time : {sum(self.query_times)}")
        # logging.info(f"Avg Query time : {sum(self.query_times) / len(self.query_times)}")
        logging.info(f"Parse Failed Count : {self.parse_failed_count}")
        logging.info(f"Validate Failed Count : {self.validate_failed_count}")
        
        logging.info(f"Total Intersection Decision Count : {self.intersection_decision_count}")
        logging.info(f"Total Query Count : {self.query_times}")
        logging.info("==================================================")

# lane_occpy_avg_speed_relation_table = []
# def get_lane_occupancy_and_avg_speed(lane_id):
#     try:
#         occupancy = round(traci.lane.getLastStepOccupancy(lane_id), 3)
#         avg_speed = round(traci.lane.getLastStepMeanSpeed(lane_id), 3)
#     except Exception as e:
#         logging.error(f"Failed to get lane occupancy and speed for lane {lane_id}: {e}")
#         return None, None
#     return occupancy, avg_speed

# def iqr_outliers_numpy(x, fence=1.5, keep='inside', ignore_nan=True):
#     """
#     x: 1D array-like
#     fence: IQR 倍數，常用 1.5（極端離群可用 3.0）
#     keep: 'inside' -> 回傳未離群的資料；'outside' -> 離群資料
#     ignore_nan: True 時僅用非 NaN 計算分位數
#     """
#     x = np.asarray(x, dtype=float)
#     if ignore_nan:
#         q1, q3 = np.nanpercentile(x, [25, 75])
#     else:
#         q1, q3 = np.percentile(x, [25, 75])
#     iqr = q3 - q1
#     lower, upper = q1 - fence * iqr, q3 + fence * iqr

#     mask_valid = np.isfinite(x)
#     mask_out = np.zeros_like(x, dtype=bool)
#     mask_out[mask_valid] = (x[mask_valid] < lower) | (x[mask_valid] > upper)

#     if keep == 'inside':
#         return ~mask_out, x[~mask_out]
#     elif keep == 'outside':
#         return mask_out, x[mask_out]
#     else:
#         raise ValueError("keep must be 'inside' or 'outside'")
    
    

def greenshields_speed_to_occpy(vehicle_speeds, v_normal = 10.0, k_jam = 0.45) -> float:
    """
    根據 Greenshields 模型，速度與密度的關係為線性關係
    k = k_jam * (1 - v / v_normal)
    其中 k 為密度, v 為當前測量的平均速度, k_jam 為堵塞密度, v_normal 為沒塞車時的正常速度
    """
    arr = np.asarray(vehicle_speeds, dtype=float)
    # 過濾 NaN/Inf
    arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return 0.0

    # 以 nanmean 增強穩健性
    v = float(np.nanmean(arr))

    # 參數檢查
    if not np.isfinite(v) or not np.isfinite(v_normal) or not np.isfinite(k_jam):
        return 0.0

    k = k_jam * (1.0 - v / v_normal)
    # 合理區間剪裁；不要用 abs 以免掩蓋不合理值
    k = float(np.clip(k, 0.0, k_jam))
    return k

def _trim_both_tails(arr: np.ndarray, trim: float) -> np.ndarray:
    """去掉速度分佈兩側的極端值（雙尾比例 trim）。"""
    arr = np.asarray(arr, dtype=float)
    arr = arr[np.isfinite(arr)]
    
    if arr.size == 0 or trim <= 0.0 or arr.size < 10:
        return arr
    if trim >= 0.5:
        return np.array([], dtype=float)

    try:
        lo, hi = np.percentile(arr, [trim * 100.0, 100.0 - trim * 100.0])
    except Exception:
        return arr
    
    if not np.isfinite(lo) or not np.isfinite(hi) or lo >= hi:
        return arr
    # print("lo, hi:", lo, hi)
    # 保留區間內（含端點）的值
    trimmed = arr[(arr >= lo) & (arr <= hi)]
    return trimmed if trimmed.size > 0 else arr


def get_heading_direction(angle):
    """
    根據角度分類方向（可以根據 map 的佈局微調閾值）
    """
    if 45 <= angle < 135:
        return "north"
    elif 135 <= angle < 225:
        return "west"
    elif 225 <= angle < 315:
        return "south"
    else:
        return "east"
    
def get_heading(shape, outgoing_lane = True):
    """
    取得車道方向：用 shape 中前兩個點估算角度
    outgoing_lane : 
        True : emg vehicle即將抵達的intersection的所有outgoing lane, 若要考慮靠近路口的點 (要找出前面兩個點)
        False : emg lane (相對於incoming lane來說, 若要考慮靠近路口的點, 要找出最後兩個點)
    """
    if outgoing_lane:
        x0, y0 = shape[0]
        x1, y1 = shape[1]
        dx = x1 - x0
        dy = y1 - y0
    else:
        x0, y0 = shape[-1]
        x1, y1 = shape[-2]
        dx = x1 - x0
        dy = y1 - y0
    return math.atan2(dy, dx)

def angle_diff(h1, h2):
    # 返回角度差（0 ~ pi）
    diff = abs(h1 - h2) % (2 * math.pi)
    return min(diff, 2 * math.pi - diff)

# Best Case : 當緊急車輛靠近直接轉為綠燈
def control_traffic_for_emergency(veh_id):
    if veh_id not in traci.vehicle.getIDList():
        return

    next_tls = traci.vehicle.getNextTLS(veh_id)

    if next_tls:
        tls_id, _, dist, state = next_tls[0]
        angle = traci.vehicle.getAngle(veh_id)
        direction = get_heading_direction(angle)

        print(f"{veh_id} approaching {tls_id} from {direction}, distance = {dist}")

        G_state = ''.join(['G' if c.lower() in 'rgy' else c for c in traci.trafficlight.getRedYellowGreenState(tls_id)])
        traci.trafficlight.setRedYellowGreenState(tls_id, G_state)

def getLaneIDsFromEdgeID(edge_id):
    num_lanes = traci.edge.getLaneNumber(edge_id)
    return [f"{edge_id}_{i}" for i in range(num_lanes)]

def getLanesOccupancy(lane_id):
    if GREENSHIELDS:
        vids_on_lane = traci.lane.getLastStepVehicleIDs(lane_id)
        vehicle_speed_list = [traci.vehicle.getSpeed(vid) for vid in vids_on_lane]
        vehicle_speeds = np.array(vehicle_speed_list)
        vehicle_speeds = _trim_both_tails(vehicle_speeds, trim=0.1)
        # v = np.mean(vehicle_speeds)
        # print(f"[Greenshields] lane id : {lane_id}, vehicle avg speeds : {v}, occpy_before : {round(traci.lane.getLastStepOccupancy(lane_id), 3)}, occpy_after : {round(greenshields_speed_to_occpy(vehicle_speeds), 3)}")
        return round(greenshields_speed_to_occpy(vehicle_speed_list), 3)
    else:
        return round(traci.lane.getLastStepOccupancy(lane_id), 3)

def getEdgesOccupancy(edge_id):
    try:
        lane_ids = getLaneIDsFromEdgeID(edge_id)
    except:
        return 0
    sum_of_ocpy = 0
    for lid in lane_ids:
        sum_of_ocpy += getLanesOccupancy(lid)
        
    ocpy = sum_of_ocpy / len(lane_ids)
    ocpy = round(ocpy, 3)
    # print(f"[Occupancy] edge id : {edge_id}, occupancy : {ocpy}")
    return ocpy

pre_next_edge_map = {}
def getNextRouteId(veh_id):
    global pre_next_edge_map
    
    route = traci.vehicle.getRoute(veh_id)
    current_id = traci.vehicle.getRouteIndex(veh_id) # 取得當前走到第幾個edge
    next_edges = route[current_id + 1:]
    
    if len(next_edges) == 0:
        logging.warning("There are not exist next edge.")
        return None

    if veh_id not in pre_next_edge_map.keys() or next_edges[0] != pre_next_edge_map[veh_id]:
        pre_next_edge_map[veh_id] = next_edges[0]
        logging.info(f"Ambulance {veh_id}'s Next Edge : {next_edges[0]}")

    return next_edges[0]

def get_lane_intersection_id(lane_id):
    try:
        net = readNet(net_xml)
        edge_id = lane_id.rsplit("_", 1)[0]
        edge = net.getEdge(edge_id)
        intersection = edge.getToNode()
        return intersection.getID()
    except Exception as e:
        logging.error(f"Failed to get junction ID for lane {lane_id}: {e}")
        return None

def get_approaching_intersections_and_distances(vehID, distance_threshold = 200):
    if vehID not in traci.vehicle.getIDList():
        return [], []
    route = traci.vehicle.getRoute(vehID)
    current_edge_id = traci.vehicle.getRoadID(vehID)
    current_lane_pos = traci.vehicle.getLanePosition(vehID)

    net = readNet(net_xml)

    total_distance = 0.0
    result_junctions = []
    distances = []
    found_current_edge = False

    for edge_id in route:
        edge = net.getEdge(edge_id)
        edge_length = edge.getLength()

        if not found_current_edge:
            if edge_id == current_edge_id:
                found_current_edge = True

                remaining_len = edge_length - current_lane_pos
                total_distance += remaining_len

                if total_distance > distance_threshold:
                    break

                to_node = edge.getToNode()
                # print(to_node)
                if to_node.getType() in ("traffic_light", "priority"):
                    result_junctions.append(to_node.getID())
                    distances.append(round(total_distance, 3))
            continue

        else:
            total_distance += edge_length
            if total_distance > distance_threshold:
                break

            to_node = edge.getToNode()
            if to_node.getType() in ("traffic_light", "priority"):
                result_junctions.append(to_node.getID())
                distances.append(round(total_distance, 3))

    return result_junctions, distances

def get_emergency_path_edges(intersection_id, veh_id):
    net = readNet(net_xml)

    route = traci.vehicle.getRoute(veh_id)
    
    junction = net.getNode(intersection_id)
    incoming = [e.getID() for e in junction.getIncoming() if e.getID() in route]
    outgoing = [e.getID() for e in junction.getOutgoing() if e.getID() in route]
    
    if len(incoming) == 0:
        logging.warning("Not Found incoming route.")
        return None, None
    if len(outgoing) == 0:
        logging.warning("Not Found outgoing route.")
        return None, None
    
    return incoming[0], outgoing[0]

def get_remaining_signal_time(tls_id):
    current_time = traci.simulation.getTime()
    next_switch_time = traci.trafficlight.getNextSwitch(tls_id)
    remaining_time = next_switch_time - current_time
    return round(remaining_time, 3)

def get_lane_signal_state(lane_id):
    lane_links = traci.lane.getLinks(lane_id)
    tls_state = None
    
    tls_map = {"r" : "red", "g" : "green", "y" : "yellow", "m" : "green", "s" : "Green light for going straight"}
    # print(f"[get_lane_signal_state] lane_id : {lane_id}, links : {lane_links}")
    try:
        for link in lane_links:
            if link[5] != "":
                tls_state = tls_map[link[5].lower()]
                break
    except Exception as e:
        logging.error(f"Failed to get signal state for lane {lane_id}: {e}")
        return None
        
    return tls_state

def get_tls_id_from_lane_id(lane_id):
    try:
        for tls_id in traci.trafficlight.getIDList():
            controlled_lanes = traci.trafficlight.getControlledLanes(tls_id)
            if lane_id in controlled_lanes:
                return tls_id
                
    except Exception as e:
        logging.error(f"Failed to get TLS ID from lane ID {lane_id}: {e}")
        return None

    return None

def get_ith_traffic_light_info(i, veh_id):
    next_tls = traci.vehicle.getNextTLS(veh_id)

    if i >= len(next_tls):
        return None

    tls_id, link_index, dist, current_state = next_tls[i]
    remaining_time = get_remaining_signal_time(tls_id)

    # 取得 phase 邏輯
    logic_defs = traci.trafficlight.getCompleteRedYellowGreenDefinition(tls_id)
    if logic_defs:
        logic = logic_defs[0]
        phases = [(p.state, p.duration) for p in logic.getPhases()]
    else:
        phases = []

    return {
        "tls_id": tls_id,
        "current_state": current_state.lower(),
        "remaining_time": remaining_time,
        "phase_logic": phases  # list of (state, duration)
    }

# 把 target lane 的 traffic light phase 的狀態從 'g' 擴展到 'G'
def expand_to_uppercase_g(phase: str, target_index: int) -> str:
    states = list(phase)
    states[target_index] = 'G'
    i = target_index - 1
    while i >= 0 and states[i] == 'g':
        states[i] = 'G'
        i -= 1
    
    i = target_index + 1
    while i < len(states) and states[i] == 'g':
        states[i] = 'G'
        i += 1
    
    return ''.join(states)
    
def set_custom_phase(tls_id, phase, target_index):
    phase = expand_to_uppercase_g(phase, target_index)
    traci.trafficlight.setRedYellowGreenState(tls_id, phase)
    tls_control[tls_id] = (traci.simulation.getTime(), traci.trafficlight.getProgram(tls_id))

# def safe_switch_phase_to_allow_emergency(veh_id, dist_threshold=50, ocpy_threshold=0.5):
#     next_tls = traci.vehicle.getNextTLS(veh_id)
#     if not next_tls:
#         logging.debug(f"[{veh_id}] 沒有即將接觸的號誌")
#         return

#     tls_id, link_index, dist, current_state = next_tls[0]
#     next_edge = getNextRouteId(veh_id)
    
#     if dist > dist_threshold:
#         logging.debug(f"[{veh_id}] 距離 {tls_id} 還有 {dist} 公尺 (> {dist_threshold})")
#         return
    
#     if next_edge is None or getEdgesOccupancy(next_edge) > ocpy_threshold:
#         logging.debug(f"[{veh_id}] 下一段道路 ({next_edge}) 擁擠")
#         return

#     logic = traci.trafficlight.getCompleteRedYellowGreenDefinition(tls_id)[0]

#     for i, phase in enumerate(logic.getPhases()):
#         print(f"phase : {phase}")
#         if phase.state[link_index] in ['G', 'g']:
#             traci.trafficlight.setPhase(tls_id, i)
#             logging.debug(f"[{veh_id}] 提前切換 {tls_id} 至允許通行的相位 index={i}")
#             return

def safe_switch_phase_to_allow_emergency(veh_id, dist_threshold=50, ocpy_threshold=0.5, hold_time=5):
    """
    提前切換號誌以允許救護車通行，並在 hold_time 秒後恢復原本的號誌循環
    """
    next_tls = traci.vehicle.getNextTLS(veh_id)
    if not next_tls:
        logging.debug(f"[{veh_id}] 沒有即將接觸的號誌")
        return

    tls_id, link_index, dist, current_state = next_tls[0]
    next_edge = getNextRouteId(veh_id)
    
    # if dist > dist_threshold:
    #     logging.debug(f"[{veh_id}] 距離 {tls_id} 還有 {dist} 公尺 (> {dist_threshold})")
    #     return
    
    # if next_edge is None or getEdgesOccupancy(next_edge) > ocpy_threshold:
    #     logging.debug(f"[{veh_id}] 下一段道路 ({next_edge}) 擁擠")
    #     return

    logic = traci.trafficlight.getCompleteRedYellowGreenDefinition(tls_id)[0]

    for i, phase in enumerate(logic.getPhases()):
        if phase.state[link_index] in ['G', 'g']:
            # 提前切換到允許通行的 phase
            traci.trafficlight.setPhase(tls_id, i)
            # 設定維持時間，之後會自動恢復原本的號誌 schedule
            traci.trafficlight.setPhaseDuration(tls_id, hold_time)
            
            logging.debug(f"[{veh_id}] 提前切換 {tls_id} 至允許通行相位 index={i}，維持 {hold_time} 秒後自動恢復")
            return

def llm_switch_phase_to_allow_emergency(sr, veh_id):
    def build_SAT_ctx():
        """
        SAT : Decision for Stuck and Trigger CPA Analysis
        """
        ambulane_lane = traci.vehicle.getLaneID(veh_id)
        emg_SAT_info = {
            "ambulance_speed": round(traci.vehicle.getSpeed(veh_id), 3),
            "ambulance_lane": ambulane_lane,
            "ambulance_lane_signal": get_lane_signal_state(ambulane_lane),
            "ambulance_waiting_time": round(traci.vehicle.getWaitingTime(veh_id), 3),
            "ambulance_lane_occupancy": getLanesOccupancy(ambulane_lane),
            "last_cpa_trigger_time": None,
            "lane_occupancy_before": {},
            "lane_occupancy_after": {},
            "last_cpa_blocking_path": [],
            "last_cpa_priority_order": [],
        }
        
        emg_SAT_info["ambulance_waiting_time"] = traci.simulation.getTime() - sr.emg_last_moving_time[veh_id]
             
        if sr.emg_last_query_cpa_time.get(veh_id) is not None:
            emg_SAT_info["last_cpa_trigger_time"] = traci.simulation.getTime() - sr.emg_last_query_cpa_time[veh_id]
            emg_SAT_info["last_cpa_priority_order"] = sr.emg_last_query_cpa_info[veh_id]["output"]["priority_order"]
            emg_SAT_info["last_cpa_blocking_path"] = sr.emg_last_query_cpa_info[veh_id]["output"]["blocking_path"]
            for i, congestion_lane in enumerate(sr.emg_last_query_cpa_info[veh_id]["input_ctx"]["congestion_lanes_relationship"]):
                lane_id = congestion_lane["lane_id"]
                emg_SAT_info["lane_occupancy_before"][lane_id] = congestion_lane["occupancy"]
                emg_SAT_info["lane_occupancy_after"][lane_id] = getLanesOccupancy(lane_id)
                # SAT query 時順便更新 lane occupancy, 防止 SAT 每次都做出不需要重新 trigger cpa 的 decision
                sr.emg_last_query_cpa_info[veh_id]["input_ctx"]["congestion_lanes_relationship"][i]["occupancy"] = emg_SAT_info["lane_occupancy_after"][lane_id]
        else:
            return None
            
        return emg_SAT_info
        
    def build_CPA_ctx():
        emg_CPA_info = {
            "ambulance_lane" : None,
            "ambulance_lane_occupancy" : None,
            "congestion_lanes_relationship" : []
        }
        ambulane_lane = traci.vehicle.getLaneID(veh_id)
        
        intersection_id = None
        approaching_intersections, _ = get_approaching_intersections_and_distances(veh_id, distance_threshold = 20000)
        if len(approaching_intersections) == 0:
            logging.info(f"[{veh_id}] No approaching intersections found for CPA.")
            return None
        else:
            intersection_id = approaching_intersections[0]
        bfs_bp = bfs_blocking_path_info(ambulane_lane, intersection_id, occupancy_threshold=0.5)
        if len(bfs_bp) <= 1:
            logging.info(f"[{veh_id}] No outgoing lanes found for CPA.")
            return None
        
        emg_CPA_info["ambulance_lane"] = bfs_bp[0]["lane_id"]
        emg_CPA_info["ambulance_lane_occupancy"] = bfs_bp[0]["occupancy"]

        for bp in bfs_bp[1:]:
            lane_id = bp["lane_id"]
            lane_occupancy = bp["occupancy"]
            from_intersection = bp["from_intersection"]
            to_intersection = bp["to_intersection"]

            # 取得交通號誌狀態
            tls_state = get_lane_signal_state(lane_id)
            if tls_state is None:
                continue

            emg_CPA_info["congestion_lanes_relationship"].append({
                "lane_id": lane_id,
                "occupancy": lane_occupancy,
                "tls_state": tls_state,
                "from_intersection": from_intersection,
                "to_intersection": to_intersection
            })
        return emg_CPA_info
            
    def build_traffic_ctx():
        """
        emg_info:
            emergency_vehicle_present : whether exist a emg veh (True or False)
            current_speed : 救護車當前的時速 (m/s)
            
        intersections_info: 多個交叉路口
            [
                intersection_info :
                    intersection_id : 路口id,
                    tls_id : 交通號誌id,
                    tls_state : 當前狀態 green, red, yellow,
                    upstream_occupancy : 上游擁塞程度,
                    downstream_occupancy : 下游擁塞程度,
                    distance : 距離路口的距離,
                    remaining_signal_time : 以救護車為第一視角之交通號誌剩餘時間,
                    signal_switch_logic : 號誌轉換邏輯,
                    has_preemption_support : 是否支援強制轉換,
                    (rescue_vehicle_eta_to_intersections) 抵達時間先不做
            ]
        """

        emg_info = {
            "emergency_vehicle_present" : True,
            "current_speed" : round(traci.vehicle.getSpeed(veh_id), 3)
        }

        intersections_info = []
        approaching_intersections, distances = get_approaching_intersections_and_distances(veh_id, distance_threshold = 1000)
        for i, junction_id in enumerate(approaching_intersections):
            intersection_info = {}
            incoming_edge_id, outgoing_edge_id = get_emergency_path_edges(junction_id, veh_id)
            intersection_info["upstream_occupancy"] = getEdgesOccupancy(incoming_edge_id)
            intersection_info["downstream_occupancy"] = getEdgesOccupancy(outgoing_edge_id)
            intersection_info["distance"] = distances[i]
            intersection_info["eta"] = round(distances[i] / max(emg_info["current_speed"], 0.001), 3)
            tl_info = get_ith_traffic_light_info(i, veh_id)
            if tl_info == None:
                continue
            intersection_info["tls_id"] = tl_info["tls_id"]
            ts_dict = {"g": "green", "r": "red", "y": "yellow", "s": "Green light for going straight"}
            intersection_info["tls_state"] = ts_dict[tl_info["current_state"]]
            intersection_info["remaining_signal_time"] = tl_info["remaining_time"]
            # intersection_info["signal_switch_logic"] = tl_info["phase_logic"]
            intersection_info["has_preemption_support"] = True

            # print(f" ========== junction : {junction_id} =============")
            # print(f"[edgeConnection] find incoming {incoming_edge_id}, outgoing {outgoing_edge_id}")
            # print(f"[occupancy] upstream : {intersection_info['upstream_occupancy']}, downstream : {intersection_info['downstream_occupancy']}")
            # print(f"[tls_info] state : {intersection_info['tls_state']}, remaining time : {intersection_info['remaining_signal_time']}")
            # print(f"[distance] {distances[i]}")

            # print(intersection_info)
            # print(" =================================================")
            intersections_info.append(intersection_info)
        
        if intersections_info == []:
            logging.info(f"[{veh_id}] No approaching intersections found.")
            return None
        # print("")
        
        traffic_ctx = {
           "emg_info" : emg_info,
           "intersections_info" : intersections_info
        }
        return traffic_ctx

    def bfs_blocking_path_info(current_lane, current_intersection_id, occupancy_threshold=0.5):
        """
        從 current_lane 出發，使用 BFS 擴展 downstream lanes,
        只保留 occupancy 超過 threshold 的 lane,並紀錄其階層。
        """
        net = readNet(net_xml)
        visited = set()
        
        queue = deque([(current_intersection_id, 0)])
        blocking_path = []
        blocking_path.append({"lane_id": current_lane, "level": 0, "occupancy": getLanesOccupancy(current_lane), "from_intersection": None})

        while queue:
            intersection_id, level = queue.popleft()
            junction = net.getNode(intersection_id)
            outgoing_edges = junction.getOutgoing()
            
            for edge in outgoing_edges:
                blocking_edge = False
                if edge.getID() in visited:
                    continue
                visited.add(edge.getID())
                
                for i in range(edge.getLaneNumber()):
                    lane_id = f"{edge.getID()}_{i}"
                    if getLanesOccupancy(lane_id) >= occupancy_threshold:
                        blocking_edge = True
                        blocking_path.append({"lane_id": lane_id, "level": level + 1, "occupancy": getLanesOccupancy(lane_id), "from_intersection": intersection_id, "to_intersection": edge.getToNode().getID()})
                        # print(lane_id, get_lane_signal_state(lane_id))
                
                if blocking_edge:
                    queue.append((edge.getToNode().getID(), level + 1))
        # print(blocking_path)  
        return blocking_path

    def forceSignalControl_for_ambulance(tls_id, duration=10.0):
        logging.debug(f"tls_id : {tls_id}")
        route = traci.vehicle.getRoute(veh_id)
        # current_edge = traci.vehicle.getRoadID(veh_id)

        if tls_id not in traci.trafficlight.getIDList():
            logging.warning(f"LLM response a error tls id : {tls_id}.")
            return
        
        controlled_links = traci.trafficlight.getControlledLinks(tls_id)

        tls_controlled_edges = {(link[0], link[1]) for links in controlled_links for link in links}
        # target_link_index = None
        target_link_index = []
        logging.debug("==========================")
        logging.debug(f"forceSignalControl=> tls id: {tls_id}, tls ctrl edges : {list(tls_controlled_edges)}")
        
        
        from_edge = None
        to_edge = None
        for i, edge_candidate in enumerate(route):
            # logging.debug(edge_candidate)
            for tce in tls_controlled_edges:
                if i + 1 == len(route):
                    break
                # logging.debug(f"tls_controlled_edges : =========> {tce}")
                # logging.debug(f"route : =========> {edge_candidate}, next route : ========> {route[i + 1]}")
                if edge_candidate in tce[0] and route[i + 1] in tce[1]:
                    # logging.debug(f"[{veh_id}] Found tls-controlled edge : {edge_candidate}")
                    from_edge = tce[0]
                    to_edge = tce[1]
                    break
            if from_edge is not None:
                break
        logging.debug("==========================")
                
        if from_edge is None or to_edge is None:
            logging.error(f"[{veh_id}] Cannot find TLS-controlled edge for tls={tls_id}")
            return
        logging.info(f"tls_id : {tls_id} ,from edge : {from_edge}, to edge : {to_edge}")
        logging.debug(f"[{veh_id}] Controlled Links : {controlled_links}")
        for index, links in enumerate(controlled_links):
            for link in links:
                # logging.debug(f"link_index={index}, from_edge={link[0]}")
                # logging.debug(f"link[0]={link[0]}, link[1]={link[1]}")
                # if from_edge == link[0] and link[1] == to_edge:
                #     target_link_index = index
                #     break
                if from_edge == link[0]:
                    target_link_index.append(index)
            # if target_link_index is not None:
            #     break

        # if target_link_index is None:
        #     logging.error(f"[{veh_id}] Can't Find next_edge={from_edge} Correspond link_index in tls={tls_id}")
        #     return
        if target_link_index == []:
            logging.error(f"[{veh_id}] Can't Find from_edge={from_edge} Correspond link_index in tls={tls_id}")
            return

        logic = traci.trafficlight.getCompleteRedYellowGreenDefinition(tls_id)[0]
        for i, phase in enumerate(logic.getPhases()):
            # 此車道的方位皆要綠燈
            find_all_green = True
            for tli in target_link_index:
                if phase.state[tli] not in ['G', 'g']:
                    find_all_green = False
                    break
            # if phase.state[target_link_index] in ['G', 'g']:
            if find_all_green:
                traci.trafficlight.setPhase(tls_id, i)
                traci.trafficlight.setPhaseDuration(tls_id, phaseDuration = min(duration, 50.0))
                # set_custom_phase(tls_id, phase.state, target_link_index)
                # print("target link index : ", target_link_index, "phase state : ", p)
                logging.info(f"[{veh_id}] Success to change {tls_id} to green.")
                return
    
    def forceSignalControl_for_CPA(lane_id):
        tls_id = get_tls_id_from_lane_id(lane_id)
        # ctrl_edge = traci.lane.getEdgeID(lane_id)
        if tls_id is None:
            logging.warning(f"Can't find tls_id for lane {lane_id}.")
            return
        controlled_links = traci.trafficlight.getControlledLinks(tls_id)
        # target_link_index = None
        target_link_index = []
        for index, links in enumerate(controlled_links):
            for link in links:
                if lane_id == link[0]:
                    # target_link_index = index
                    target_link_index.append(index)
                
        if target_link_index == []:
            logging.warning(f"Can't find lane={lane_id} Correspond link_index in tls={tls_id}")
            return
        
        logic = traci.trafficlight.getCompleteRedYellowGreenDefinition(tls_id)[0]
        for i, phase in enumerate(logic.getPhases()):
            find_all_green = True
            for tli in target_link_index:
                if phase.state[tli] not in ['G', 'g']:
                    find_all_green = False
                    break
            # if phase.state[target_link_index] in ['G']:
            if find_all_green:
                traci.trafficlight.setPhase(tls_id, i)
                traci.trafficlight.setPhaseDuration(tls_id, phaseDuration = 30.0)
                # set_custom_phase(tls_id, phase.state, target_link_index)
                # print("target link index : ", target_link_index, "phase state : ", p)
                logging.info(f"Set {tls_id} to green phase {index} for lane {lane_id}")
                return
    
    def llm_signal_decision(traffic_ctx):
        """
        Using LLM for traffic signal decision-making.
        """
        check_all_green = True
        for intersec_info in traffic_ctx["intersections_info"]:
            if intersec_info["tls_state"] == "red" or intersec_info["tls_state"] == "yellow" or intersec_info["tls_state"] == "Green light for going straight":
                check_all_green = False
                break
        
        if check_all_green:
            if SIMULATE_ON_MQTT:
                return None, None, {}
            else:
                return None, None

        prompt = build_query_message_for_decision(traffic_ctx)
        
        # llm_response = query_llm(prompt)
        # cur_t = time.time()
        llm_response = generate(prompt, model_name)
        # print("predict time:", time.time() - cur_t)
        decisions = extract_decision_json(llm_response, model_name=model_name)
        eTAs = {}
        sr.query_times += 1
        
        if decisions:
            sr.emg_last_query_time[veh_id] = traci.simulation.getTime()
            
            # validate_failed = False
            try:
                for _, tls_id in enumerate(decisions):
                    sc = decisions[tls_id]["signal_change"]
                    sr.intersection_decision_count += 1
                    eTA = 0.0
                    if sc["action"] != validate_signal_decision(traffic_ctx, tls_id):
                        sr.validate_failed_count += 1
                        logging.error("!!!!!!!!!! LLM made an invalid decision !!!!!!!!!!")
                        logging.error(prompt)
                        logging.error(f"The LLM's decision for {tls_id} is: {sc['action']}")
                        logging.error(f"The reason is : {sc['reason']}")
                        if model_name == "inference" and sc["action"] == "KeepCurrent":
                            for ii in traffic_ctx["intersections_info"]:
                                if ii["tls_id"] == tls_id:
                                    eTA = ii["distance"] / traffic_ctx["emg_info"]["current_speed"] if traffic_ctx["emg_info"]["current_speed"] > 0 else float('inf')
                            decisions[tls_id]["signal_change"] = "ForceGreen"
                            if not SIMULATE_ON_MQTT:
                                forceSignalControl_for_ambulance(tls_id, duration = eTA + 5.0)
                        else:
                            decisions[tls_id]["signal_change"] = "KeepCurrent"
                            continue
                    elif sc["action"] == "ForceGreen":
                        for ii in traffic_ctx["intersections_info"]:
                            if ii["tls_id"] == tls_id:
                                eTA = ii["distance"] / traffic_ctx["emg_info"]["current_speed"] if traffic_ctx["emg_info"]["current_speed"] > 0 else float('inf')
                        if not SIMULATE_ON_MQTT:
                            forceSignalControl_for_ambulance(tls_id, duration = eTA + 5.0)
                    eTAs[tls_id] = eTA
                    logging.info(f"The LLM's decision for {tls_id} is: {sc['action']}")
                    logging.info(f"The reason is : {sc['reason']}")
            except Exception as e:
                sr.parse_failed_count += 1
                print(e)
                print(decisions)
                decisions = None
                pass
        else:
            sr.parse_failed_count += 1
        time.sleep(0.1)
        if SIMULATE_ON_MQTT:
            return prompt, decisions, eTAs
        return prompt, decisions
    
    def llm_CPA_decision():
        CPA_ctx = build_CPA_ctx()
        if CPA_ctx is None or CPA_ctx["congestion_lanes_relationship"] == []:
            return None
        prompt_CPA = build_query_message_for_CPA(CPA_ctx)
        logging.info(f"----------------CPA query----------------\n {prompt_CPA}\n-------------------")
        # llm_response = query_llm(prompt_CPA)
        llm_response = generate(prompt_CPA, model_name) 
        logging.info(f"----------------CPA response----------------\n {llm_response}\n-------------------")
        CPA_result = extract_decision_json(llm_response, model_name=model_name)
        sr.query_times += 1
        if CPA_result:
            # print(f"[{veh_id}] LLM CPA Decision : {CPA_result}")
            sr.emg_last_query_cpa_time[veh_id] = traci.simulation.getTime()
            sr.emg_last_query_cpa_info[veh_id] = {"input_ctx": CPA_ctx, "output": CPA_result}
            if CPA_result.get("blocking_path") is not None:
                blocking_path = CPA_result["blocking_path"]
                logging.info(f"blocking_paths : {blocking_path}")
            if CPA_result.get("priority_order") is not None and len(CPA_result["priority_order"]) > 0:
                logging.info(f"LLM recommends prioritizing lanes_id: {CPA_result['priority_order']}. Initiating LLM signal control...")
                if not SIMULATE_ON_MQTT:
                    for blocking_lane in CPA_result["priority_order"]:
                        forceSignalControl_for_CPA(blocking_lane)
                return CPA_result["priority_order"]
        else:
            sr.parse_failed_count += 1
            return None
    
    def llm_SAT_decision():
        SAT_ctx = build_SAT_ctx()
        if SAT_ctx is None:
            return True
        prompt_SAT = build_query_message_for_SAT(SAT_ctx)
        logging.info(f"----------------SAT query----------------\n {prompt_SAT}\n-------------------")
        # llm_response = query_llm(prompt_SAT)
        llm_response = generate(prompt_SAT, model_name)
        logging.info(f"----------------SAT response----------------\n {llm_response}\n-------------------")
        SAT_result = extract_decision_json(llm_response, model_name=model_name)
        sr.query_times += 1
        if SAT_result:
            # print(f"[{veh_id}] LLM CPA Decision : {SAT_result}")
            if SAT_result.get("is_stuck") and not SAT_result["trigger_cpa"]:
                logging.info("Stuck and Trigger LLM considers the ambulance to be in a stuck state, but since there was an improving trend after the previous CPA, it determines that triggering a new CPA is not necessary.")
            elif SAT_result.get("is_stuck") and SAT_result["trigger_cpa"]:
                logging.info("Stuck and Trigger LLM determines that the ambulance is currently in a stuck state and decides that a CPA query needs to be triggered. The system then proceeds to execute the CPA-LLM trigger.")
                return True
        else:
            sr.parse_failed_count += 1
        return False
    
    # def is_vehicle_stuck(threshold=0.5, window=5):
    #     history = sr.emg_last_speed.get(veh_id, [])
    #     if len(history) < window:
    #         return False
    #     return all(s < threshold for s in history[-window:])

    traffic_ctx = build_traffic_ctx()
    if traffic_ctx is None:
        # print(f"[{veh_id}] No traffic context available.")
        return
    else:
        # prompt, decisions, eTA = llm_signal_decision(traffic_ctx)
        if SIMULATE_ON_MQTT:
            prompt, decisions, eTAs = llm_signal_decision(traffic_ctx)
        else:
            prompt, decisions = llm_signal_decision(traffic_ctx)
        if prompt is None or decisions is None:
            logging.info(f"[{veh_id}] Since the prompt is None or the decisions are None, this LLM decision is skipped.")
            return
        if decisions != None:
            logging.debug(f"[{veh_id}] LLM Prompt : {prompt}")
            logging.debug(f"[{veh_id}] LLM Decision : {decisions}")
            if SIMULATE_ON_MQTT:
                pub_q.put({
                    "type": "llm_signal_decision",
                    "simulate_time": traci.simulation.getTime(),
                    "veh_id": veh_id,
                    "eTA": eTAs,
                    "decisions" : decisions
                })
        if llm_SAT_decision():
            control_order = llm_CPA_decision()
            if control_order is not None and SIMULATE_ON_MQTT:
                pub_q.put({
                    "type": "llm_CPA_decision",
                    "simulate_time": traci.simulation.getTime(),
                    "veh_id": veh_id,
                    "decisions" : control_order
                })
            
    time.sleep(0.1)

def check_query_time(previous_query_time, query_interval = 5) -> bool: 
    return traci.simulation.getTime() - previous_query_time >= query_interval

def format_sft_entry(user_input, model_output):
    return {
        # "prompt": f"{user_input.strip()}\n{model_output.strip()}\n<end_of_turn>"
        "prompt": user_input.strip(),
        "response": model_output.strip()
    }

def safe_sync_tls(t):
    """
    t: dict from frame with keys: tls_id, state (string), phase_index (int), remaining (float)
    """
    tls_id = t.get("tls_id")
    if tls_id is None:
        return

    try:
        # get logic and phases
        logic_list = traci.trafficlight.getCompleteRedYellowGreenDefinition(tls_id)
        if not logic_list:
            print(f"[TLS] no logic for {tls_id}")
            return
        logic = logic_list[0]  # assume first program
        phases = logic.getPhases()
        n_phases = len(phases)
        expected_state_len = len(phases[0].state) if n_phases > 0 else 0

        # incoming values
        incoming_idx = t.get("phase_index")
        incoming_state = t.get("state")
        incoming_remaining = t.get("remaining", None)

        # 1) If phase_index is provided and valid -> set phase
        if incoming_idx is not None:
            try:
                idx = int(incoming_idx)
            except Exception:
                idx = None

            if idx is not None and 0 <= idx < n_phases:
                # valid: set phase and duration
                traci.trafficlight.setPhase(tls_id, idx)
                if incoming_remaining is not None:
                    # setPhaseDuration expects float
                    try:
                        traci.trafficlight.setPhaseDuration(tls_id, float(incoming_remaining))
                    except Exception:
                        pass
                return
            else:
                print(f"[WARN] incoming phase_index {incoming_idx} invalid for {tls_id} (allowed 0..{n_phases-1})")

        # 2) Try to use state string if present and compatible
        if incoming_state is not None:
            if expected_state_len == len(incoming_state):
                # quick attempt: set state string directly
                try:
                    traci.trafficlight.setRedYellowGreenState(tls_id, incoming_state)
                    # optionally set phase duration (SUMO will choose matching phase index if any)
                    if incoming_remaining is not None:
                        try:
                            traci.trafficlight.setPhaseDuration(tls_id, float(incoming_remaining))
                        except Exception:
                            pass
                    return
                except traci.TraCIException as e:
                    print(f"[WARN] setRedYellowGreenState failed for {tls_id}: {e}")
            else:
                # try to match incoming_state to an existing phase (best match)
                best_idx = None
                best_score = -1
                for i, p in enumerate(phases):
                    # score by matching characters (G/g same as present)
                    score = sum(1 for a,b in zip(p.state, incoming_state[:len(p.state)]) if a==b)
                    if score > best_score:
                        best_score = score
                        best_idx = i
                if best_idx is not None and best_score > 0:
                    print(f"[INFO] mapping incoming state -> phase {best_idx} for {tls_id} (score {best_score})")
                    traci.trafficlight.setPhase(tls_id, best_idx)
                    if incoming_remaining is not None:
                        try:
                            traci.trafficlight.setPhaseDuration(tls_id, float(incoming_remaining))
                        except Exception:
                            pass
                    return
                else:
                    print(f"[WARN] couldn't match incoming state length {len(incoming_state)} to TLS {tls_id} phases (expected {expected_state_len})")

        # 3) fallback: do nothing (avoid raising error)
        print(f"[WARN] skipping TLS update for {tls_id}: invalid index/state or mismatch with current program")

    except traci.TraCIException as e:
        print(f"[ERROR] TraCI error when syncing TLS {tls_id}: {e}")
    except Exception as e:
        print(f"[ERROR] unexpected error when syncing TLS {tls_id}: {e}")
        
def apply_frame_to_sumo(frame, sr):
    global last_time
    sim_time = int(frame["sim_time"])

    if sim_time < last_time:
        return
    last_time = sim_time
    
    current_time = int(traci.simulation.getTime())
    while current_time + 1 < sim_time:
        try:
            traci.simulationStep()
            current_time = int(traci.simulation.getTime())
        except traci.TraCIException:
            print(f"[WARN] simulationStep failed at time={current_time}")
            break

    # existing_ids = set(traci.vehicle.getIDList())
    
    for vid in frame.get("events", {}).get("arrived_ids", []):
        if vid in car_set:
            if vid in sr.emg_depart_time:
                sr.emg_travel_time[vid] = sim_time - sr.emg_depart_time[vid]
            if vid in traci.vehicle.getIDList():
                traci.vehicle.remove(vid)
            car_set.discard(vid)

    for v in frame.get("vehicles", []):
        vid = v["veh_id"]
        if vid not in car_set or vid not in traci.vehicle.getIDList():
            rid = f"r_{vid}"
            route_edges = v.get("route_edges") or []
            try:
                if route_edges:
                    if rid not in traci.route.getIDList():
                        traci.route.add(rid, route_edges)
                else:
                    edge_id = v.get("edge_id")
                    if rid not in traci.route.getIDList() and edge_id:
                        traci.route.add(rid, [edge_id])
                traci.vehicle.add(vid, routeID=rid, typeID=v["type_id"])
                traci.vehicle.setSpeedMode(vid, 0)  # 允許硬同步
                car_set.add(vid)
            except traci.TraCIException:
                pass

    update_vid = set()
    for v in frame.get("vehicles", []):
        vid = v["veh_id"]
        if vid in car_set:
            update_vid.add(vid)
            x, y = v.get("x"), v.get("y")
            angle = v.get("angle", 0.0)
            edge = v.get("edge_id")
            lane = v.get("lane_id")
            lanePos = v.get("lane_pos", 0.0)
            speed = v.get("speed", 0.0)
            if lane:
                try:
                    lane_index = int(str(lane).rsplit('_', 1)[1])
                except Exception:
                    lane_index = 0

            try:
                if x is not None and y is not None and edge is not None:
                    # lane 索引用 0 或依需要解析 lane_id 最後的 _N
                    # traci.vehicle.moveToXY(vid, edgeID=edge, lane=0, x=x, y=y, angle=angle, keepRoute=2)
                    # print("good")
                    traci.vehicle.moveToXY(vid, edgeID=edge, lane=lane_index, x=x, y=y, angle=angle, keepRoute=1)
                elif lane is not None:
                    traci.vehicle.moveTo(vid, lane, lanePos)
                    # print(f"Not good,x={x}, y={y} vid={vid}, edge={edge}, lane={lane}, lanePos={lanePos}")
                traci.vehicle.setSpeed(vid, speed)
            except traci.TraCIException:
                print(f"Not good, x={x}, y={y}, vid={vid}, edge={edge}, lane={lane}, lanePos={lanePos}")
                pass
    
    # No compensation, keep stopping if no update
    if not COMPENSATION:
        for vid in car_set - update_vid:
            try:
                if vid in traci.vehicle.getIDList():
                    traci.vehicle.setSpeed(vid, 0.0)
            except traci.TraCIException:
                pass

    # 同步號誌
    for t in frame.get("tls", []):
        try:
            # tls_id = t["tls_id"]
            # traci.trafficlight.setRedYellowGreenState(tls_id, t["state"])
            # traci.trafficlight.setPhase(tls_id, t["phase_index"])
            # traci.trafficlight.setPhaseDuration(tls_id, t["remaining"])
            safe_sync_tls(t)
        except traci.TraCIException:
            pass
    
    while current_time < sim_time:
        try:
            traci.simulationStep()
            current_time = int(traci.simulation.getTime())
        except traci.TraCIException:
            print(f"[WARN] simulationStep failed at time={current_time}")
            break
        
# Continuously monitor whether there are LLM control decisions that need to be published to the physical side.
def start_publisher_worker(client, topic, qos=1):
    def worker():
        while True:
            try:
                item = pub_q.get()
                if item is None:
                    break

                payload = json.dumps(item, separators=(',', ':'))
                info = client.publish(topic, payload=payload, qos=qos)

                if qos > 0:
                    info.wait_for_publish(timeout=2.0)

                if info.rc != 0:
                    print(f"[PUBLISHER] Publish failed rc={info.rc}")
                else:
                    # print(f"[PUBLISHER] Sent to {topic} qos={qos}")
                    continue

            except Exception as e:
                print("[PUBLISHER] Error:", e)
                time.sleep(0.1)
            finally:
                pub_q.task_done()
    t = threading.Thread(target=worker, daemon=True)
    t.start()
    return t

def run():
    sr = SIMULATE_RECORD()
    client_subscribe = None
    client_publish = None
    traci.start(sumoCmd)
    if SIMULATE_ON_MQTT:
        previous_query_time = {}
        client_subscribe = mqttSUB.connect_mqtt(BROKER_HOST, BROKER_PORT, TOPIC=TOPIC_FRAME, client_id="virtual_subscriber")
        mqttSUB.subscribe(client_subscribe, frame_q, TOPIC_FRAME)
        client_subscribe.loop_start()
        client_publish = mqttPUB.connect_mqtt(BROKER_HOST, BROKER_PORT, client_id="virtual_publisher")
        start_publisher_worker(client_publish, TOPIC_CONTROL)
        current_ids = None
        try:
            while True:
                try:
                    frame = frame_q.get(timeout=0.1)
                    if frame["header"] == "simulation ended":
                        break
                    apply_frame_to_sumo(frame, sr)
                    time.sleep(0.1)
                    # Check whether exist emergency vehicle
                    for veh_id in traci.vehicle.getIDList():
                        veh_type = traci.vehicle.getTypeID(veh_id)
                        if veh_type == emg_type:
                            if veh_id not in sr.emg_depart_time:
                                sr.emg_depart_time[veh_id] = traci.vehicle.getDeparture(veh_id)
                            # If there are multiple emergency vehicles, only process the one with the smaller ID each time
                            if current_ids is not None and current_ids != veh_id:
                                if current_ids in traci.vehicle.getIDList():
                                    continue
                                else:
                                    current_ids = veh_id
                            else:
                                current_ids = veh_id
                        if veh_type == emg_type and previous_query_time.get(veh_id) is None:
                            sr.emg_depart_time[veh_id] = traci.vehicle.getDeparture(veh_id)
                            previous_query_time[veh_id] = traci.simulation.getTime()
                        if veh_type == emg_type:
                            sr.emg_waiting_time[veh_id] = traci.vehicle.getAccumulatedWaitingTime(veh_id)
                            
                        if veh_id not in sr.emg_last_speed:
                            sr.emg_last_speed[veh_id] = []
                        sr.emg_last_speed[veh_id].append(traci.vehicle.getSpeed(veh_id))

                        if veh_id not in sr.emg_last_moving_time:
                            sr.emg_last_moving_time[veh_id] = 0
                        else:
                            if traci.vehicle.getSpeed(veh_id) > 0:
                                sr.emg_last_moving_time[veh_id] = traci.simulation.getTime()
                        
                        # if there is an emergency vehicle, we need to control the traffic light using LLM, and send LLM Control Decision to Physical by MQTT 
                        if veh_type == emg_type and check_query_time(previous_query_time[veh_id], query_interval = 10):
                            # sr.emg_travel_time[veh_id] = traci.simulation.getTime() - traci.vehicle.getDeparture(veh_id)                      
                            
                            previous_query_time[veh_id] = traci.simulation.getTime()
                            # control_traffic_for_emergency(veh_id) # Best Case
                            # safe_switch_phase_to_allow_emergency(veh_id) # Optimal Case
                            llm_switch_phase_to_allow_emergency(sr, veh_id) # LLM Case
                        else:
                            sr.vehs[veh_id] = traci.vehicle.getAccumulatedWaitingTime(veh_id)
                    pub_q.put({
                        "type": "frame_ack",
                        "simulate_time": traci.simulation.getTime(),
                    })
                except queue.Empty:
                    time.sleep(1)
                    continue
        except KeyboardInterrupt:
            logging.info("Simulation interrupted by user.")
        finally:
            logging.info("Closing MQTT client_subscribe and stopping simulation.")
            if client_subscribe:
                client_subscribe.loop_stop()
                client_subscribe.disconnect()
            if client_publish:
                client_publish.loop_stop()
                client_publish.disconnect()
    
    else:
        previous_query_time = {}
        while traci.simulation.getMinExpectedNumber() > 0:
            traci.simulationStep()
            
            # delete_keys = []
            # for k, v in tls_control.items():
            #     if traci.simulation.getTime() - v[0] >= 50:
            #         traci.trafficlight.setProgram(k, "0")
            #         delete_keys.append(k)
            #         # print(f"[{k}] Reverted TLS state to: {original_state}")

            # for k in delete_keys:
            #     del tls_control[k]
            
            for veh_id in traci.vehicle.getIDList():
                veh_type = traci.vehicle.getTypeID(veh_id)
                if veh_type == emg_type:
                    sr.emg_waiting_time[veh_id] = traci.vehicle.getAccumulatedWaitingTime(veh_id)
         
                if veh_type == emg_type and previous_query_time.get(veh_id) is None:
                    previous_query_time[veh_id] = traci.simulation.getTime()
                    
                if veh_id not in sr.emg_last_speed:
                    sr.emg_last_speed[veh_id] =  []
                sr.emg_last_speed[veh_id].append(traci.vehicle.getSpeed(veh_id))

                if veh_id not in sr.emg_last_moving_time:
                    sr.emg_last_moving_time[veh_id] = 0
                else:
                    if traci.vehicle.getSpeed(veh_id) > 0:
                        sr.emg_last_moving_time[veh_id] = traci.simulation.getTime()
                    
                if veh_type == emg_type and check_query_time(previous_query_time[veh_id], query_interval = 10):
                    sr.emg_travel_time[veh_id] = traci.simulation.getTime() - traci.vehicle.getDeparture(veh_id)
                    
                    previous_query_time[veh_id] = traci.simulation.getTime()
                    # control_traffic_for_emergency(veh_id) # Best Case
                    # safe_switch_phase_to_allow_emergency(veh_id) # Optimal Case
                    llm_switch_phase_to_allow_emergency(sr, veh_id) # LLM Case
                else:
                    sr.vehs[veh_id] = traci.vehicle.getAccumulatedWaitingTime(veh_id)
                
            time.sleep(0.1)
        
        # logging.info("Total number of queries made: ", len(datasets))
    
    for k in sr.emg_travel_time.keys():
        logging.info(f"Ambulance vehicle with ID {k} took a total of {sr.emg_travel_time[k]} seconds to reach its destination.")
    sr.ambulances_count = len(sr.emg_travel_time.keys())
    sr.veh_count = len(sr.vehs.keys())
    sr.total_simulate_time = traci.simulation.getTime()

    sr.calculate_average_waiting_time()
    sr.print_simulate_info()
    
    traci.close()

run()