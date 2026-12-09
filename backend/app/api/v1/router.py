"""Version 1 API router aggregation."""

from fastapi import APIRouter

from app.api.v1.endpoints.admin import router as admin_router
from app.api.v1.endpoints.admin_departments import router as admin_departments_router
from app.api.v1.endpoints.admin_hospitals import router as admin_hospitals_router
from app.api.v1.endpoints.admin_specialties import router as admin_specialties_router
from app.api.v1.endpoints.ai_conversations import router as ai_conversations_router
from app.api.v1.endpoints.ai_extraction import router as ai_extraction_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.coordination import router as coordination_router
from app.api.v1.endpoints.health import router as health_router
from app.api.v1.endpoints.hospital_resources import router as hospital_resources_router
from app.api.v1.endpoints.hospitals import router as hospitals_router
from app.api.v1.endpoints.liaison_dashboard import router as liaison_dashboard_router
from app.api.v1.endpoints.matching import router as matching_router
from app.api.v1.endpoints.notifications import router as notifications_router
from app.api.v1.endpoints.referral_documents import router as referral_documents_router
from app.api.v1.endpoints.referrals import router as referrals_router
from app.api.v1.endpoints.users import router as users_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(hospitals_router)
api_v1_router.include_router(hospital_resources_router)
api_v1_router.include_router(liaison_dashboard_router)
api_v1_router.include_router(ai_conversations_router)
api_v1_router.include_router(ai_extraction_router)
api_v1_router.include_router(referral_documents_router)
api_v1_router.include_router(matching_router)
api_v1_router.include_router(referrals_router)
api_v1_router.include_router(coordination_router)
api_v1_router.include_router(notifications_router)
api_v1_router.include_router(admin_router)
api_v1_router.include_router(admin_hospitals_router)
api_v1_router.include_router(admin_departments_router)
api_v1_router.include_router(admin_specialties_router)
