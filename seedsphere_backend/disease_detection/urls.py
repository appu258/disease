from django.urls import path
from .views import (
    register, login, forgot_password, get_profile,
    detect_disease,
    user_dashboard, admin_dashboard,
    get_diseases, get_disease_detail,
)

urlpatterns = [
    path("register",                     register),
    path("login",                        login),
    path("forgot-password",              forgot_password),
    path("profile",                      get_profile),
    path("detect/",                      detect_disease),
    path("dashboard/user",               user_dashboard),
    path("dashboard/admin",              admin_dashboard),
    path("diseases/",                    get_diseases),
    path("diseases/<str:disease_name>/", get_disease_detail),
]
