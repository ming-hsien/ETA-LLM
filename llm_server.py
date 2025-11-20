import os
from pathlib import Path
from fastapi import FastAPI
from pydantic import BaseModel
from huggingface_hub import snapshot_download
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
import torch
from peft import PeftModel

# 讓 CUDA error 在正確位置報出
os.environ["CUDA_LAUNCH_BLOCKING"] = "1"

use_custom_model = True

# model_name = "google/gemma-3-4b-it"
# model_name = "Qwen/Qwen3-8B"
# model_name = "Qwen/Qwen3-0.6B"
model_name = "Qwen/Qwen3-4B"
lora_path = "./output_Qwen3-4B/checkpoint-30903"
model_dir = Path("model/", model_name.split('/')[1])

model, tokenizer = None, None

def custom_model():
    tokenizer = AutoTokenizer.from_pretrained(
        lora_path, 
        trust_remote_code=True
    )
    # special_tokens = ["<start_of_turn>", "<end_of_turn>"]
    # tokenizer.add_special_tokens({"additional_special_tokens": special_tokens})
    # bnb_config = BitsAndBytesConfig(
    #     load_in_4bit=True,
    #     bnb_4bit_compute_dtype=torch.bfloat16,
    #     bnb_4bit_use_double_quant=True,
    #     bnb_4bit_quant_type="nf4"
    # )

    model = AutoModelForCausalLM.from_pretrained(
        model_dir,
        device_map="auto",
        torch_dtype="auto"
    )

    model = PeftModel.from_pretrained(model, lora_path)

    # model.resize_token_embeddings(len(tokenizer))

    torch.cuda.empty_cache()

    return model, tokenizer

def model_download():
    if not model_dir.is_dir():
        print(f"[INFO] Downloading model {model_name}...")
        snapshot_download(repo_id=model_name, local_dir=model_dir)
    else:
        print(f"[INFO] {model_name} already exists!")


if use_custom_model:
    model_download()
    model, tokenizer = custom_model()
else:
    model_download()
    tokenizer = AutoTokenizer.from_pretrained(model_dir, trust_remote_code=True)
    model = AutoModelForCausalLM.from_pretrained(
        model_dir,
        device_map="auto",
        load_in_4bit=True,
        torch_dtype=torch.bfloat16
    )
    model.resize_token_embeddings(len(tokenizer))
    torch.cuda.empty_cache()

class GemmaQueryInput(BaseModel):
    prompt: str
    max_new_tokens: int = 2048

app = FastAPI()

@app.post("/query")
async def llm_Server(data: GemmaQueryInput):
    try:
        prompt = data.prompt

        # 限制輸入長度避免超過模型位置編碼限制
        inputs = tokenizer(
            prompt,
            return_tensors="pt",
            truncation=True,
            max_length=2048
        ).to(model.device)

        if tokenizer.pad_token_id is None:
            tokenizer.pad_token_id = tokenizer.eos_token_id

        with torch.inference_mode():
            outputs = model.generate(
                **inputs,
                max_new_tokens=min(data.max_new_tokens, 2048 - inputs.input_ids.shape[1]),
                do_sample=True,
                temperature=0.7,
                top_p=0.9,
                pad_token_id=tokenizer.eos_token_id
            )

        generated_text = tokenizer.decode(outputs[0], skip_special_tokens=True)

        last_model_reply = generated_text.split("<start_of_turn>model\n")[-1].split("<end_of_turn>")[0].strip()

        torch.cuda.empty_cache()
        torch.cuda.ipc_collect()

        return {"success": True, "response": last_model_reply}

    except Exception as e:
        import traceback
        err_trace = traceback.format_exc()
        return {"success": False, "error": str(e), "trace": err_trace}
