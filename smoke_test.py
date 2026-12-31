import base64
import os
import time
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

client = OpenAI(
    base_url="https://api.tokenfactory.nebius.com/v1/",
    api_key=os.environ["NEBIUS_API_KEY"],
)

with open("test.png", "rb") as f:
    b64 = base64.b64encode(f.read()).decode("utf-8")

t0 = time.time()
resp = client.chat.completions.create(
    model="nvidia/Nemotron-3.5-Super-VL",
    max_tokens=1500,
    temperature=0.0,
    extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    messages=[
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": (
                        "Return ONLY valid JSON with keys: "
                        "subject (string), visible_details (list of strings), "
                        "uncertain_elements (list of strings). Be factual."
                    ),
                },
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{b64}"},
                },
            ],
        }
    ],
)

content = resp.choices[0].message.content
if isinstance(content, list):
    content = "".join(part.get("text", "") for part in content if isinstance(part, dict))

print(f"Latency: {time.time() - t0:.2f}s | Usage: {resp.usage}")
print(content)
