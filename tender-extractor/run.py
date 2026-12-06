"""Start the app:  python run.py   (opens your browser automatically)."""
import os
import threading
import webbrowser

try:
    from dotenv import load_dotenv
    load_dotenv()                       # reads GEMINI_API_KEY from the .env file
except ImportError:
    pass

import uvicorn


def main():
    port = int(os.environ.get("PORT", "8000"))
    # 127.0.0.1 = only this computer can open the app. Hosting sets HOST=0.0.0.0.
    host = os.environ.get("HOST", "127.0.0.1")
    if host in ("127.0.0.1", "localhost"):
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    print(f"Tender Brief is running at http://127.0.0.1:{port}  (press Ctrl+C to stop)")
    uvicorn.run("app.main:app", host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
