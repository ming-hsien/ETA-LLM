# 基於大型語言模型的機率型5G數位孿生之緊急車輛號誌控制研究 (Probabilistic 5G Digital Twin for Emergency Vehicle Signal Control using Large Language Models)


本系統為碩士論文研究實作，目標為提升緊急車輛（如救護車）在城市交通中的通行效率，結合 SUMO 交通模擬、MQTT 通訊與大型語言模型（LLM）推理能力，達成可擴展、可控且可追蹤的智慧號誌控制架構。

## 整體系統共包含幾個主要模組：
- Fine-tune Dataset Generation
- Fine-tune Method
- Run Simulate by General-LLM
- Run Simulate by ETA-LLM

## Fine-tune Dataset Generation
利用 SUMO 模擬與指定大型語言模型（如 `openai/gpt-oss-20b`）產生高品質推理資料，用於後續小型語言模型的微調訓練。

### 執行指令：
```bash
./generate_dataset.sh <SIMULATE_TIME> <INSERTION_RATE> <MAP_NAME>
```

- `<SIMULATE_TIME>`： 隨機模擬的時長 (ex: 3600)
- `<INSERTION_RATE>`：隨機車流產生的數量 (ex: 3600)
- `<MAP_NAME>`：要使用的 SUMO 地圖 (例如：`map_hospital`)

產出格式包括三階段推理資料：
- `General Signal Decision`
- `Stuck and Trigger CPA`
- `CPA Path Planning`

## Fine-tune Method
在HPC上
```bash
python train.py
```
## Run Simulate
建立一個config.yaml
```yaml
MQTT_BROKER:
  IP: YOUR_BROKER_IP
  port: 1883

google_ai_studio_key: "YOUR_GOOGLE_AI_STUDIO_KEY"
groq_api_key : "YOUR_GROQ_API_KEY"
```

### 可調參數:
- simulate/virtual.py
    - GREENSHIELDS : 是否需要用 Greenshields 模型計算車道佔用率
    - SIMULATE_ON_MQTT : 虛擬端的車流資訊來源是否為實體端
    - COMPENSATION : 是否需要維持實體端未送達的車輛速度 (SIMULATE_ON_MQTT=True才需要用到這個)
    - model_name : 要使用的 LLM model，如果是用 `openai/gpt-oss-20b` or `gemma-3-27b-it`，記得要設定 config 的 api key，如果是用inference，記得要 run `llm_server.py`
- simulate/physical.py
    - Delay simulation config : 可以不用管這個
    - NUM_VEHICLES : 本次模擬的總車輛數 (手動改)
    - MOCK_PROBABILITY : MOCK 車輛比率 (Probabilistic Digital Twin)
### 純跑虛擬端 (不跑Digital Twin)
設定 `simulate/virtual.py` 的 `SIMULATE_ON_MQTT` 為 False
```bash
python -m simulate.virtual
```
### 跑 Digital Twin 版本
設定 `simulate/virtual.py` 的 `SIMULATE_ON_MQTT` 為 True
```bash
python -m simulate.virtual
```
接著開實體端
```bash
python -m simulate.physical
```

### Run inference model
fine-tune 後的 model 在 output_Qwen3-4B/checkpoint-30903，可以直接跑
```bash
./run_llm_server.sh
```

