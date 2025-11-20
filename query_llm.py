from transformers import AutoModelForCausalLM, AutoTokenizer, pipeline, BitsAndBytesConfig
import torch
from huggingface_hub import snapshot_download

from groq import Groq

import re
import json
import yaml
from pathlib import Path

import requests

# from ollama import chat, Client
# from ollama import ChatResponse

import base64
import os
# from google import genai
import google.generativeai as genai
from google.genai import types

with open("config.yaml", "r") as f:
    config = yaml.safe_load(f)

google_ai_studio_key = config["google_ai_studio_key"]
groq_api_key = config["groq_api_key"]

def query_llm(prompt):
    response = requests.post("http://localhost:8686/query", json={
        "prompt": prompt,
        "max_new_tokens": 2048
    })
    try:
        res_json = response.json()
    except Exception as e:
        return f"Invalid JSON response: {e}"

    if res_json.get("success"):
        return res_json["response"]
    else:
        return f"Error: {res_json.get('error', 'Unknown error')}"

client = Groq(api_key=groq_api_key)
def generate(prompt, model_name):
    # client = Client(
    #     api_key=os.environ.get(google_ai_studio_key)  # 確保 key 是字串 key 而不是變數名
    # )
    
    if model_name == "inference":
        return query_llm(prompt)
    
    elif model_name == "openai/gpt-oss-20b" or model_name == "llama-3.3-70b-versatile":
        chat_completion = client.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            # model="llama-3.3-70b-versatile"
            model=model_name
            # model="llama-3.1-8b-instant",
            # model="qwen/qwen3-32b"
        )
        return chat_completion.choices[0].message.content
    
    elif model_name == "gemma-3-27b-it" or model_name == "gemma-3-4b-it" or model_name == "gemma-3-12b-it":
        genai.configure(api_key = google_ai_studio_key)
        model = genai.GenerativeModel(model_name)
        return model.generate_content(prompt).candidates[0].content.parts[0].text

    
def extract_decision_json(text: str, model_name) -> dict:
    try:
        # text_parse = text.split("model")[-1].split("json")[-1].strip("```")
        if model_name == "qwen3-32b":
            text_parse = text.split("</think>")[-1].split("```json")[-1].strip("```")
        elif model_name == "openai/gpt-oss-20b":
            text_parse = text.split("model")[-1].split("```json")[-1].strip(" `\n")
        elif model_name == "llama-3.3-70b-versatile":
            text_parse = text.split("```json")[-1].split('`')[0].strip(" \n")
        elif model_name == "inference":
            text_parse = text.split("Output:")[-1].strip(" `\n")
        elif model_name == "gemma-3-27b-it":
            text_parse = text.split("Output:")[-1].split("json")[-1].strip(" `\n")
        elif model_name == "gemma-3-4b-it" or model_name == "gemma-3-12b-it":
            text_parse = text.split("```json")[-1].strip(" `\n")
            
        if not text_parse:
            raise ValueError("Can't find json structure!")

        return json.loads(text_parse)
    except Exception as e:
        print(f"[ERROR]Parse Decision Failed : {e}, {text}")
        return None
    
def build_query_message_for_decision(traffic_ctx):
    prompt = """
        Instruction:
        You are a decision-making model in an intelligent traffic signal control system, designed to assist emergency vehicles in passing through intersections safely and quickly.

        You will be given a list of intersections, each with its own traffic signal state and context. For each intersection, please make decision:
        - Whether the current traffic signal needs to be changed (signal_change).

        Your output must follow this specification:
        - Output should be in standard JSON format.
        - The top-level keys must be exactly the TLS IDs (tls_id) provided in the input
        - For each intersection, provide a signal_change object with two fields:
            - action: one of the two values ONLY — "ForceGreen" or "KeepCurrent".
            - reason: a concise explanation for your decision.
        - For each intersection, include:
            tls_id: {{
                "signal_change": {{
                    "action": "ForceGreen" | "KeepCurrent",
                    "reason": "<concise explanation with numbers>"
                }}
            }}
        - All fields must be valid and correctly formatted.
        - If tls_state is green, the answer "ForceGreen" should not appear.
        
        Decision Rules you must follow:
        - Compute ETA = distance / current_speed. If speed = 0, treat as "vehicle stopped" (ETA → very large).
        - If has_preemption_support = false → KeepCurrent (reason: preemption not supported).
        - If tls_state = green → KeepCurrent (reason: already green).
        - If tls_state = red:
            * If ETA < remaining_signal_time → ForceGreen (vehicle would arrive before current red ends).
            * Else if ETA ≥ remaining_signal_time:
                * If current_speed > 5.0 → KeepCurrent (vehicle is far and fast, signal will switch before arrival).
                * Else if current_speed ≤ 5.0:
                    - If this intersection is the first in the list (ith_idx = 0) → ForceGreen (vehicle is already close and slow).
                    - Else if upstream_occupancy < 0.25 → KeepCurrent (no upstream congestion, vehicle can wait).
                    - Else → ForceGreen (vehicle is stuck or congested).
                * Otherwise → ForceGreen.
        - If tls_state = yellow → KeepCurrent (reason: transitional state).
        Input:
        {}
        Output:
    """.strip()
    query = prompt.format(json.dumps({
            "emergency_vehicle_present": traffic_ctx["emg_info"]["emergency_vehicle_present"],
            "current_speed": traffic_ctx["emg_info"]["current_speed"],
            # "intersections_info": [json.dumps(intersection_info) for intersection_info in traffic_ctx["intersections_info"]]
            "intersections_info": traffic_ctx["intersections_info"]
        }, indent=2)
    )
    # gemma_prompt = f"<start_of_turn>user\n{query}\n<end_of_turn>\n<start_of_turn>model\n"
    return query

# Congestion Propagation Analysis Query Message Builder (擁塞分析)
def build_query_message_for_CPA(CPA_ctx):
    prompt = """
            Instruction:
            You are a traffic reasoning agent. Your task is to analyze congestion based on the provided traffic network information.
            You are given the current state of the traffic network and the position of an ambulance that is unable to proceed despite having a green light. Your objectives are:
            Analyze how congestion propagates from the ambulance's lane into downstream lanes.
            Identify the sequence of lanes (blocking_path) that are contributing to the blockage.

            Recommend which intersections should have their signals switched to green in order to resolve the issue.
            
            Your output must follow this specification:
            - Output should be in standard JSON format.
            - The output must include the following three top-level keys:
                - blocking_path: a list of lane IDs representing the sequence of lanes through which congestion propagates, starting from the ambulance’s lane.
                - priority_order: a subset list of lane IDs from blocking_path, indicating which lanes should be prioritized for clearance to resolve the blockage.
                - recommendation: a concise natural language explanation describing which lane(s) should be addressed first and why.
            - All fields must be valid and correctly formatted.
            - The result must reflect a logical analysis of the provided traffic network information.
            Important: Output ONLY valid JSON. Do not include explanations or extra text outside the JSON object.
            
            Input:
            {}
            Output:
    """.strip()
    query = prompt.format(json.dumps({
            "ambulance_lane": CPA_ctx["ambulance_lane"],
            "ambulance_lane_occupancy": CPA_ctx["ambulance_lane_occupancy"],
            "congestion_lanes_relationship": CPA_ctx["congestion_lanes_relationship"]
        }, indent=2)
    )
    
    return query

# SAT : Stuck Check and Trigger
def build_query_message_for_SAT(SAT_ctx):
    prompt = """
            You are a reasoning agent responsible for managing emergency vehicle traffic flow.
            Your task is to determine:
            1. Whether the emergency vehicle is currently stuck
            2. Whether another Congestion Propagation Analysis (CPA) should be triggered
            - A new CPA should be triggered if:
            - The ambulance is stuck and the previous CPA did not significantly improve flow (i.e., occupancy stayed the same or increased)
            Important: Output ONLY valid JSON. Do not include explanations or extra text outside the JSON object.
            Input:
            {}
            Please output your decision in the following JSON format:
            ```json
            {{
                "is_stuck": true or false,
                "trigger_cpa": true or false,
                "reason": "Explain your decision concisely. Reference key indicators like occupancy change or waiting time."
            }}
            Output:
    """.strip()
    
    query = prompt.format(json.dumps({
            "ambulance_speed": SAT_ctx["ambulance_speed"],
            "ambulance_lane": SAT_ctx["ambulance_lane"],
            "ambulance_lane_signal": SAT_ctx["ambulance_lane_signal"],
            "ambulance_waiting_time": SAT_ctx["ambulance_waiting_time"],
            "ambulance_lane_occupancy": SAT_ctx["ambulance_lane_occupancy"],
            "last_cpa_trigger_time": SAT_ctx["last_cpa_trigger_time"],
            "lane_occupancy_before": SAT_ctx["lane_occupancy_before"],
            "lane_occupancy_after": SAT_ctx["lane_occupancy_after"],
            "last_cpa_blocking_path": SAT_ctx["last_cpa_blocking_path"],
            "last_cpa_priority_order": SAT_ctx["last_cpa_priority_order"],
            # "lane_vehicle_outflow": SAT_ctx["lane_vehicle_outflow"]
        }, indent=2)
    )
    return query