from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from app.routers import auth, beneficiaries, users, split_rules, wallets, split_runs, transactions, dashboard, webhooks, salary_account



app = FastAPI(title="PaySplit API", version="0.1.0")
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(beneficiaries.router)
app.include_router(split_rules.router)
app.include_router(wallets.router)
app.include_router(split_runs.router)
app.include_router(transactions.router)
app.include_router(dashboard.router)
app.include_router(webhooks.router)
app.include_router(salary_account.router)


@app.exception_handler(RequestValidationError)
async def sanitized_validation_errors(_request: Request, exc: RequestValidationError):
    # Validation errors must not echo submitted BVN/NIN or other request data.
    safe_errors = [
        {key: value for key, value in error.items() if key not in {"input", "ctx"}}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": safe_errors})


@app.get("/health")
def health():
    return {"status": "ok"}
