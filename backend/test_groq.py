import os
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq

# Load variables from project root .env and backend/.env
backend_dir = Path(__file__).resolve().parent
project_root = backend_dir.parent
load_dotenv(project_root / ".env", override=False)
load_dotenv(backend_dir / ".env", override=False)


def main() -> None:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY is missing. Copy .env.example to .env and set GROQ_API_KEY before running this test."
        )

    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip() or "llama-3.3-70b-versatile"
    client = Groq(api_key=api_key)

    chat_completion = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": "Say exactly this line: Groq is working for the RFP hackathon."},
        ],
    )
    print(chat_completion.choices[0].message.content)


if __name__ == "__main__":
    main()
