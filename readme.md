# 基於大型語言模型之交通號誌協作控制決策與緊急救援場景應用研究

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