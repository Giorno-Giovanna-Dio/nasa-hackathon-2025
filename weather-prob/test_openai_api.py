import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

print("KEY:", os.getenv("OPENAI_API_KEY")[:10])  # 前10碼驗證

resp = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Hello, test success?"}],
)
print(resp.choices[0].message.content)