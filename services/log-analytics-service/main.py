from fastapi import FastAPI

app = FastAPI(title="log-analytics-service")


@app.get("/health")
async def health():
	return {"status": "healthy", "service": "log-analytics-service"}


@app.get("/api/v1")
async def api_root():
	return {"service": "log-analytics-service"}


if __name__ == "__main__":
	import uvicorn
	uvicorn.run("main:app", host="0.0.0.0", port=8002)
