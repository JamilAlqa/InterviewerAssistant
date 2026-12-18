from fastapi import FastAPI

app = FastAPI(title="AI Interviewer")


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
