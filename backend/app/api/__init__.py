from fastapi import APIRouter

from app.api import (
    accounts,
    attachments,
    auth,
    budgets,
    categories,
    export,
    goals,
    imports,
    loans,
    notifications,
    payees,
    reconciliations,
    reports,
    rules,
    saved_searches,
    schedules,
    search,
    system,
    tags,
    transactions,
    transfers,
    users,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(accounts.router)
api_router.include_router(reconciliations.router)
api_router.include_router(loans.router)
api_router.include_router(categories.router)
api_router.include_router(tags.router)
api_router.include_router(payees.router)
api_router.include_router(transactions.router)
api_router.include_router(attachments.router)
api_router.include_router(transfers.router)
api_router.include_router(imports.router)
api_router.include_router(budgets.router)
api_router.include_router(goals.router)
api_router.include_router(schedules.router)
api_router.include_router(rules.router)
api_router.include_router(notifications.router)
api_router.include_router(saved_searches.router)
api_router.include_router(reports.router)
api_router.include_router(export.router)
api_router.include_router(system.router)
api_router.include_router(search.router)
