from pathlib import Path
from transformers import AutoTokenizer, AutoModelForCausalLM, TrainingArguments, Trainer, DataCollatorForLanguageModeling
from datasets import load_dataset, concatenate_datasets, Dataset
from peft import get_peft_model, LoraConfig, TaskType
import os
from trl import SFTTrainer, SFTConfig

import random

# model_name = "google/gemma-3-4b-pt"
# model_name = "Qwen/Qwen3-0.6B"
# model_name = "Qwen/Qwen3-8B"
model_name = "Qwen/Qwen3-4B"


model_dir = Path("model/", model_name.split('/')[1])
# print(model_dir)
# data_dirs = ["./data/map_hospital", "./data/map_zhubei_small"]
data_dirs = ["./data/gpt-oss-20b/map_hospital", "./data/gemma_27b/map_zhubei_small"]
output_dir = f"./output_{model_name.split('/')[1]}"
# special_tokens = ["<start_of_turn>", "<end_of_turn>"]

# tokenizer = AutoTokenizer.from_pretrained(model_dir, cache_dir="model/")
# tokenizer.add_special_tokens({"additional_special_tokens": special_tokens})

def random_select(data, n=10000):
    if len(data) <= n:
        return data
    data = data.shuffle(seed=42)
    return data.select(range(n))

# def tokenize(example):
#         return tokenizer(example["text"], truncation=True, padding="max_length", max_length=2048)

def load_datasets_general_sat_cpa():
    general_data = Dataset.from_dict({"prompt" : [], "response" : []})
    sat_data = Dataset.from_dict({"prompt" : [], "response" : []})
    cpa_data = Dataset.from_dict({"prompt" : [], "response" : []})
    for data_dir in data_dirs:
        if not Path(data_dir).exists():
            raise FileNotFoundError(f"Data directory {data_dir} does not exist.")
        if data_dir != "./data/gemma_27b/map_zhubei_small":
            general_data = concatenate_datasets([general_data, load_dataset("json", data_files=str(Path(data_dir, "general_v3.jsonl")))["train"]])
        sat_data = concatenate_datasets([sat_data, load_dataset("json", data_files=str(Path(data_dir, "sat.jsonl")))["train"]])
        cpa_data = concatenate_datasets([cpa_data, load_dataset("json", data_files=str(Path(data_dir, "cpa.jsonl")))["train"]])

    general_data = random_select(general_data)
    sat_data = random_select(sat_data)
    cpa_data = random_select(cpa_data)
    
    datalist = list(concatenate_datasets([general_data, sat_data, cpa_data]))
    for i in range(len(datalist)):
        datalist[i] = {"prompt": datalist[i]["prompt"].replace("<start_of_turn>user\n", "").replace("<end_of_turn>\n<start_of_turn>model", "").split("Example Output")[0] + "Output:\n", "completion": datalist[i]["response"]}
    # print(datalist[0])
    # print(len(datalist))
    # datalist = datalist.map(lambda ex: {
    #     "text": ex["prompt"] + ex["response"]
    # })
    # ds = datalist.rename_columns({"response": "completion"})
    # keep_cols = ["prompt", "completion"]
    # drop_cols = [c for c in ds.column_names if c not in keep_cols]
    # ds = ds.remove_columns(drop_cols)
    ds = Dataset.from_list(datalist)
    ds = ds.shuffle(seed=42)
    
    # print(ds[:5])
    
    print(len(general_data))
    print(len(sat_data))
    print(len(cpa_data))
    ds = ds.train_test_split(test_size=0.1, seed=42)
    return ds

    # tokenized_dataset = datalist.map(tokenize, batched=True, remove_columns=["text"])
    # return tokenized_dataset

# def combine_prompt_response(datalist):
#     datasets = []
#     for data in datalist:
#         datasets.append({"text": data[""]})

# def formatting_func(example):
#     # return [example['prompt'] + example['completion']]
#     return [f"<|im_start|>user\n{example['prompt']}<|im_end|>\n<|im_start|>assistant\n{example['completion']}<|im_end|>"]

def SFTmodel_setup():
    # model = AutoModelForCausalLM.from_pretrained(model_dir, cache_dir="model/")
    
    peft_config = LoraConfig(
        r=8,
        lora_alpha=32,
        # target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "up_proj", "down_proj", "gate_proj"],
        # lora_dropout=0.05,
        lora_dropout=0.1,
        bias="none",
        task_type=TaskType.CAUSAL_LM
    )

    return None, peft_config


# def model_setup():
#     model = AutoModelForCausalLM.from_pretrained(model_dir, cache_dir="model/")
#     model.resize_token_embeddings(len(tokenizer))

#     peft_config = LoraConfig(
#         r=8,
#         lora_alpha=32,
#         # target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
#         target_modules=["q_proj", "v_proj", "o_proj"],
#         # lora_dropout=0.05,
#         lora_dropout=0.1,
#         bias="none",
#         task_type=TaskType.CAUSAL_LM
#     )
#     model = get_peft_model(model, peft_config)
#     model.print_trainable_parameters()

#     return model

# def train(model, datalist):
#     training_args = TrainingArguments(
#         output_dir=output_dir,
#         per_device_train_batch_size=2,
#         num_train_epochs=3,
#         logging_steps=10,
#         logging_strategy="steps",
#         save_steps=500,
#         save_total_limit=2,
#         # learning_rate=5e-5,
#         learning_rate=1e-4,
#         fp16=True,
#         report_to=None,
#     )

#     data_collator = DataCollatorForLanguageModeling(tokenizer=tokenizer, mlm=False)
#     trainer = Trainer(
#         model=model,
#         args=training_args,
#         train_dataset=datalist,
#         tokenizer=tokenizer,
#         data_collator=data_collator
#     )

#     trainer.train()
#     model.save_pretrained(output_dir)
#     tokenizer.save_pretrained(output_dir)

if __name__ == "__main__":
    # os.makedirs(output_dir, exist_ok=True)
    # os.makedirs(model_dir, exist_ok=True)

    datalist = load_datasets_general_sat_cpa()
    # print(datalist[0])
    # model = model_setup()
    model, peft_config = SFTmodel_setup()
    # args = SFTConfig(
    #     output_dir=output_dir,         # directory to save and repository id
    #     max_length=2048,                     # max sequence length for model and packing of the dataset
    #     packing=True,                           # Groups multiple samples in the dataset into a single sequence
    #     num_train_epochs=3,                     # number of training epochs
    #     per_device_train_batch_size=1,          # batch size per device during training
    #     gradient_accumulation_steps=4,          # number of steps before performing a backward/update pass
    #     gradient_checkpointing=True,            # use gradient checkpointing to save memory
    #     optim="adamw_torch_fused",              # use fused adamw optimizer
    #     logging_steps=10,                       # log every 10 steps
    #     save_strategy="epoch",                  # save checkpoint every epoch
    #     learning_rate=2e-4,                     # learning rate, based on QLoRA paper
    #     fp16=True if torch_dtype == torch.float16 else False,   # use float16 precision
    #     bf16=True if torch_dtype == torch.bfloat16 else False,   # use bfloat16 precision
    #     max_grad_norm=0.3,                      # max gradient norm based on QLoRA paper
    #     warmup_ratio=0.03,                      # warmup ratio based on QLoRA paper
    #     lr_scheduler_type="constant",           # use constant learning rate scheduler
    #     push_to_hub=True,                       # push model to hub
    #     report_to="tensorboard",                # report metrics to tensorboard
    #     dataset_kwargs={
    #         "add_special_tokens": False, # We template with special tokens
    #         "append_concat_token": True, # Add EOS token as separator token between examples
    #     }
    # )
    # training_args = TrainingArguments(
    #     output_dir=output_dir,
    #     per_device_train_batch_size=2,
    #     num_train_epochs=3,
    #     logging_steps=10,
    #     logging_strategy="steps",
    #     save_steps=500,
    #     save_total_limit=2,
    #     # learning_rate=5e-5,
    #     learning_rate=1e-4,
    #     fp16=True,
    #     report_to=None,
    # )
    
    sft_config = SFTConfig(
        output_dir=output_dir,
        per_device_train_batch_size=2,
        num_train_epochs=3,
        logging_steps=10,
        save_strategy="steps",
        save_steps=500,
        eval_strategy="steps",
        eval_steps=200,
        save_total_limit=2,
        learning_rate=1e-4,
        fp16=True,
        report_to=None,
        completion_only_loss=True,
        dataset_text_field=None,
        logging_dir=output_dir + "/logs",
    )
    
    trainer = SFTTrainer(
        # model="Qwen/Qwen3-8B",
        model=model_name,
        train_dataset=datalist["train"],
        eval_dataset=datalist["test"],
        args=sft_config,
        peft_config=peft_config,
    )

    trainer.train()

    trainer.model.save_pretrained(output_dir)
    # tokenizer.save_pretrained(output_dir)
    
    # train(model, datalist)
    
    print("Training completed and model saved to:", output_dir)