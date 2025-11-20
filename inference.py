# Congestion Propagation Graph（CPA）Method
# Emergency traffic assistance (ETA)

import argparse
import math
import logging
from collections import deque

import logging
import json
import math
import os
import threading
import traci
from sumolib.net import readNet

import time

# from llm_server import build_gemma_chat_prompt
from query_llm import query_llm, build_query_message_for_decision, extract_decision_json, build_query_message_for_CPA, build_query_message_for_SAT


# setting
simulate_map = "map_hospital"
# simulate_map = "map_zhubei_small"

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
sumoCmd = [sumoBinary, "-c", f"{simulate_map}/osm.sumocfg"]

# emg_type = "vehicle.lincoln.mkz_2017"
emg_type = "emergency"

os.makedirs(f"./data/{simulate_map}", exist_ok=True)
datasets_save_path = f"./data/{simulate_map}/general.jsonl"
datasets_save_path_cpa = f"./data/{simulate_map}/cpa.jsonl"
datasets_save_path_sat = f"./data/{simulate_map}/sat.jsonl"


os.makedirs("logger", exist_ok=True)
ith = 1
for fn in os.listdir("logger"):
    fn_split, _ = os.path.splitext(fn)
    if simulate_map in fn_split and int(fn_split.split("_")[-1]) >= ith:
        ith = int(fn_split.split("_")[-1]) + 1
    
log_file_path = os.path.join("logger", f'{simulate_map}_{ith}.log')
logging.basicConfig(
    filename = log_file_path,
    filemode = 'w',
    level=logging.DEBUG,
    format='%(asctime)s,%(msecs)03d [%(levelname)s] %(name)s: %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logging.info("Logging started.")


# llm_switch = True
tls_control = {}

class SIMULATE_RECORD:
    def __init__(self):
        self.ambulances_count = 0
        self.emg_travel_time = {}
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
        
        self.query_times = []
        self.avg_query_time = 0.0
        self.parse_failed_count = 0
        
        self.total_simulate_time = 0
        
    def calculate_average_waiting_time(self):
        self.veh_total_waiting_time = sum(self.vehs.values())
        # print("waiting time for each veh : ", self.vehs.values())
        # print("vehicle's total waiting time : ", self.veh_total_waiting_time)
        self.veh_avg_waiting_time = self.veh_total_waiting_time / self.veh_count
    
    def print_simulate_info(self):
        logging.info("=============== Simulation Result ===============")
        logging.info(f"Number of ambulances : {self.ambulances_count}")
        for idx, tvl_time in self.emg_travel_time.items():
            logging.info(f"ambulance id : {idx}")
            logging.info(f"travel time : {tvl_time}")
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
        logging.info("==================================================")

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

def getLaneIDsFromEdgeID(edge_id):
    num_lanes = traci.edge.getLaneNumber(edge_id)
    return [f"{edge_id}_{i}" for i in range(num_lanes)]

def getLanesOccupancy(lane_id):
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
    return remaining_time

def get_lane_signal_state(lane_id):
    lane_links = traci.lane.getLinks(lane_id)
    tls_state = None
    
    tls_map = {"r" : "red", "g" : "green", "y" : "yellow", "m" : "green", "s" : None}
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
            "ambulance_waiting_time": 0,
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
            intersection_id = approaching_intersections[0]  # 取第一個路口進行分析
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
            
            tl_info = get_ith_traffic_light_info(i, veh_id)
            if tl_info == None:
                continue
            intersection_info["tls_id"] = tl_info["tls_id"]
            ts_dict = {"g": "green", "r": "red", "y": "yellow"}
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

    def traffic_network_info(current_lane, intersection_id, consider_Uturn = False):
        """
        取得 emg vehicle 視角的路網圖
        """
        net = readNet(net_xml)
        logging.debug(f"Current lane: {current_lane}, Intersection ID: {intersection_id}, Consider U-turn: {consider_Uturn}")
        junction = net.getNode(intersection_id)
        
        outgoing_edges = junction.getOutgoing()
        
        cur_lane_shape = traci.lane.getShape(current_lane)
        cur_heading = get_heading(cur_lane_shape, False)

        
        outgoing_lane_ids = []

        if consider_Uturn:
            for edge in outgoing_edges:
                for i in range(edge.getLaneNumber()):
                    outgoing_lane_ids.append(f"{edge.getID()}_{i}")
        else:
            for edge in outgoing_edges:
                for i in range(edge.getLaneNumber()):
                    lane_id = f"{edge.getID()}_{i}"
                    try:
                        lane_shape = traci.lane.getShape(lane_id)
                        lane_heading = get_heading(lane_shape)

                        # print(lane_id, amb_heading, lane_heading, angle_diff(amb_heading, lane_heading))
                        if angle_diff(cur_heading, lane_heading) > math.radians(1):
                            outgoing_lane_ids.append(lane_id)
                    except:
                        continue

        logging.debug(f"Filtered outgoing lanes: {outgoing_lane_ids}")

        traffic_network = {
            "current_lane": current_lane,
            "lanes": outgoing_lane_ids
        }
        
        return traffic_network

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

    def forceSignalControl_for_ambulance(tls_id):
        logging.debug(f"tls_id : {tls_id}")
        route = traci.vehicle.getRoute(veh_id)
        # current_edge = traci.vehicle.getRoadID(veh_id)

        if tls_id not in traci.trafficlight.getIDList():
            logging.warning(f"LLM response a error tls id : {tls_id}.")
            return
        
        controlled_links = traci.trafficlight.getControlledLinks(tls_id)

        tls_controlled_edges = {(link[0], link[1]) for links in controlled_links for link in links}
        target_link_index = None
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
                if from_edge == link[0] and link[1] == to_edge:
                    target_link_index = index
                    break
            if target_link_index is not None:
                break

        if target_link_index is None:
            logging.error(f"[{veh_id}] Can't Find next_edge={from_edge} Correspond link_index in tls={tls_id}")
            return

        logic = traci.trafficlight.getCompleteRedYellowGreenDefinition(tls_id)[0]
        for i, phase in enumerate(logic.getPhases()):
            if phase.state[target_link_index] in ['G', 'g']:
                # traci.trafficlight.setPhase(tls_id, i)
                set_custom_phase(tls_id, phase.state, target_link_index)
                # print("target link index : ", target_link_index, "phase state : ", p)
                logging.info(f"[{veh_id}] Success to change {tls_id} to green.")
                return
    
    def forceSignalControl_for_CPA(lane_id):
        """
        強制切換交通號誌到綠燈
        """
        # tls_state = get_lane_signal_state(lane_id)
        # if tls_state is None:
        #     return
        # if tls_state == "green":
        #     print(f"[INFO] Lane {lane_id} is already green.")
        #     return
        
        tls_id = get_tls_id_from_lane_id(lane_id)
        ctrl_edge = traci.lane.getEdgeID(lane_id)
        if tls_id is None:
            logging.warning(f"Can't find tls_id for lane {lane_id}.")
            return
        
        controlled_links = traci.trafficlight.getControlledLinks(tls_id)
        target_link_index = None
        for index, links in enumerate(controlled_links):
            for link in links:
                if ctrl_edge == link[0]:
                    target_link_index = index
                    break

            if target_link_index is not None:
                break
                
        if target_link_index is None:
            logging.warning(f"Can't find edge={ctrl_edge} Correspond link_index in tls={tls_id}")
            return
        
        logic = traci.trafficlight.getCompleteRedYellowGreenDefinition(tls_id)[0]
        for i, phase in enumerate(logic.getPhases()):
            if phase.state[target_link_index] in ['G', 'g']:
                set_custom_phase(tls_id, phase.state, target_link_index)
                # print("target link index : ", target_link_index, "phase state : ", p)
                logging.info(f"Set {tls_id} to green phase {index} for lane {lane_id}")
                return
    
    def forceSignalControl_for_CPA(lane_id):
        tls_id = get_tls_id_from_lane_id(lane_id)
        # ctrl_edge = traci.lane.getEdgeID(lane_id)
        if tls_id is None:
            logging.warning(f"Can't find tls_id for lane {lane_id}.")
            return
        controlled_links = traci.trafficlight.getControlledLinks(tls_id)
        target_link_index = None
        for index, links in enumerate(controlled_links):
            for link in links:
                if lane_id == link[0]:
                    target_link_index = index
                    break

            if target_link_index is not None:
                break
                
        if target_link_index is None:
            logging.warning(f"Can't find lane={lane_id} Correspond link_index in tls={tls_id}")
            return
        
        logic = traci.trafficlight.getCompleteRedYellowGreenDefinition(tls_id)[0]
        for i, phase in enumerate(logic.getPhases()):
            if phase.state[target_link_index] in ['G', 'g']:
                set_custom_phase(tls_id, phase.state, target_link_index)
                # print("target link index : ", target_link_index, "phase state : ", p)
                logging.info(f"Set {tls_id} to green phase {index} for lane {lane_id}")
                return
    
    def llm_signal_decision(traffic_ctx):
        """
        Using LLM for traffic signal decision-making.
        """
        check_all_green = True
        for intersec_info in traffic_ctx["intersections_info"]:
            if intersec_info["tls_state"] == "red":
                check_all_green = False
                break
        
        if check_all_green:
            return None, None

        prompt = build_query_message_for_decision(traffic_ctx)
        
        # llm_response = query_llm(prompt)
        llm_response = query_llm(prompt)
        decisions = extract_decision_json(llm_response)
        
        if decisions:
            write_jsonl(prompt, decisions, datasets_save_path)
            sr.emg_last_query_time[veh_id] = traci.simulation.getTime()
            for _, tls_id in enumerate(decisions):
                sc = decisions[tls_id]["signal_change"]
                if sc["action"] == "ForceGreen":
                    forceSignalControl_for_ambulance(tls_id) 
                logging.info(f"The LLM's decision for {tls_id} is: {sc['action']}")
                logging.info(f"The reason is : {sc['reason']}")
        else:
            sr.parse_failed_count += 1
        time.sleep(0.1)
        return prompt, json.dumps(decisions, indent=2)
    
    # def llm_CPA_decision():
    #     """
    #     Using LLM for CPA decision-making.
    #     """
    #     CPA_ctx = build_CPA_ctx()
    #     if CPA_ctx is None or CPA_ctx["lanes"] == []:
    #         return
    #     prompt_CPA = build_query_message_for_CPA(CPA_ctx)
    #     # print(prompt_CPA)
    #     logging.info(f"----------------CPA query----------------\n {prompt_CPA}\n-------------------")
    #     llm_response = query_llm(prompt_CPA)
    #     CPA_result = extract_decision_json(llm_response)
        
    #     if CPA_result:
    #         # print(f"[{veh_id}] LLM CPA Decision : {CPA_result}")
    #         if CPA_result.get("blocking_path") is not None:
    #             blocking_path = CPA_result["blocking_path"]
    #             logging.info(f"blocking_paths : {blocking_path}")
    #         if CPA_result.get("priority_order") is not None and len(CPA_result["priority_order"]) > 0:
    #             logging.info(f"LLM recommends prioritizing lanes_id: {CPA_result['priority_order'][0]}. Initiating LLM signal control...")
    #             forceSignalControl_for_CPA(CPA_result["priority_order"][0])
    #     else:
    #         sr.parse_failed_count += 1
    #         return
    
    def llm_CPA_decision():
        CPA_ctx = build_CPA_ctx()
        if CPA_ctx is None or CPA_ctx["congestion_lanes_relationship"] == []:
            return
        prompt_CPA = build_query_message_for_CPA(CPA_ctx)
        logging.info(f"----------------CPA query----------------\n {prompt_CPA}\n-------------------")
        # llm_response = query_llm(prompt_CPA)
        llm_response = query_llm(prompt_CPA) 
        logging.info(f"----------------CPA response----------------\n {llm_response}\n-------------------")
        CPA_result = extract_decision_json(llm_response)
        
        if CPA_result:
            write_jsonl(prompt_CPA, CPA_result, datasets_save_path_cpa)
            # print(f"[{veh_id}] LLM CPA Decision : {CPA_result}")
            sr.emg_last_query_cpa_time[veh_id] = traci.simulation.getTime()
            sr.emg_last_query_cpa_info[veh_id] = {"input_ctx": CPA_ctx, "output": CPA_result}
            if CPA_result.get("blocking_path") is not None:
                blocking_path = CPA_result["blocking_path"]
                logging.info(f"blocking_paths : {blocking_path}")
            if CPA_result.get("priority_order") is not None and len(CPA_result["priority_order"]) > 0:
                logging.info(f"LLM recommends prioritizing lanes_id: {CPA_result['priority_order']}. Initiating LLM signal control...")
                for blocking_lane in CPA_result["priority_order"]:
                    forceSignalControl_for_CPA(blocking_lane)
        else:
            sr.parse_failed_count += 1
            return
    
    def llm_SAT_decision():
        SAT_ctx = build_SAT_ctx()
        if SAT_ctx is None:
            return True
        prompt_SAT = build_query_message_for_SAT(SAT_ctx)
        logging.info(f"----------------SAT query----------------\n {prompt_SAT}\n-------------------")
        # llm_response = query_llm(prompt_SAT)
        llm_response = query_llm(prompt_SAT)
        logging.info(f"----------------SAT response----------------\n {llm_response}\n-------------------")
        SAT_result = extract_decision_json(llm_response)
    
        if SAT_result:
            # print(f"[{veh_id}] LLM CPA Decision : {SAT_result}")
            write_jsonl(prompt_SAT, SAT_result, datasets_save_path_sat)
            if SAT_result.get("is_stuck") and not SAT_result["trigger_cpa"]:
                logging.info("Stuck and Trigger LLM considers the ambulance to be in a stuck state, but since there was an improving trend after the previous CPA, it determines that triggering a new CPA is not necessary.")
            elif SAT_result.get("is_stuck") and SAT_result["trigger_cpa"]:
                logging.info("Stuck and Trigger LLM determines that the ambulance is currently in a stuck state and decides that a CPA query needs to be triggered. The system then proceeds to execute the CPA-LLM trigger.")
                return True
            
        return False
    
    def is_vehicle_stuck(threshold=0.5, window=5):
        history = sr.emg_last_speed.get(veh_id, [])
        if len(history) < window:
            return False
        return all(s < threshold for s in history[-window:])

    traffic_ctx = build_traffic_ctx()
    if traffic_ctx is None:
        # print(f"[{veh_id}] No traffic context available.")
        return
    else:
        prompt, decisions = llm_signal_decision(traffic_ctx)
        if prompt is None or decisions is None:
            logging.info(f"[{veh_id}] Since the prompt is None or the decisions are None, this LLM decision is skipped.")
            return
        if decisions != None:
            logging.debug(f"[{veh_id}] LLM Prompt : {prompt}")
            logging.debug(f"[{veh_id}] LLM Decision : {decisions}")
        if llm_SAT_decision():
            llm_CPA_decision()
        # if is_vehicle_stuck():
        #     logging.info(f"[{veh_id}] Vehicle is stuck, applying CPA decision.")
        #     # llm_CPA_decision()
        #     llm_CPA_decision()
            
    time.sleep(0.1)

def check_query_time(previous_query_time, query_interval = 5) -> bool: 
    return traci.simulation.getTime() - previous_query_time >= query_interval

def format_sft_entry(user_input, model_output):
    return {
        # "prompt": f"{user_input.strip()}\n{model_output.strip()}\n<end_of_turn>"
        "prompt": user_input.strip(),
        "response": model_output.strip()
    }

# def write_jsonl():
#     with open(datasets_save_path, "a", encoding="utf-8") as f:
#         for entry in datasets:
#             user_input = entry["input"]
#             model_output = entry["output"]
#             formatted = format_sft_entry(user_input, model_output)
#             f.write(json.dumps(formatted, ensure_ascii=False) + "\n")

def write_jsonl(prompt, response, save_path):
    return
    if type(response) is dict:
        response = json.dumps(response, indent=2)
    with open(save_path, "a", encoding="utf-8") as f:
        formatted = format_sft_entry(prompt, response)
        f.write(json.dumps(formatted, ensure_ascii=False) + "\n")
    

def run():
    sr = SIMULATE_RECORD()
    traci.start(sumoCmd)
    
    previous_query_time = {}
    while traci.simulation.getMinExpectedNumber() > 0:
        traci.simulationStep()
        
        delete_keys = []
        for k, v in tls_control.items():
            if traci.simulation.getTime() - v[0] >= 10:
                # original_state = v[1]
                # Revert the TLS state to its original state
                # traci.trafficlight.setRedYellowGreenState(k, original_state)
                
                traci.trafficlight.setProgram(k, "0")
                # traci.trafficlight.setProgram(k, v[1])
                delete_keys.append(k)
                # print(f"[{k}] Reverted TLS state to: {original_state}")

        for k in delete_keys:
            del tls_control[k]
        
        for veh_id in traci.vehicle.getIDList():
            veh_type = traci.vehicle.getTypeID(veh_id)
            if veh_type == emg_type and previous_query_time.get(veh_id) is None:
                previous_query_time[veh_id] = traci.simulation.getTime()
                
            if veh_id not in sr.emg_last_speed:
                sr.emg_last_speed[veh_id] = []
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
    
    # write_jsonl()
    logging.info(f"Saved dataset to {datasets_save_path} Successfully!")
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