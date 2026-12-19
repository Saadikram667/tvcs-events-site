from django.urls import path

from . import views as v

app_name = "staff"
urlpatterns = [
    path("", v.home_view, name="home"),
    path("login/", v.login_view, name="login"),
    path("logout/", v.logout_view, name="logout"),
    path("2fa/verify/", v.verify_view, name="2fa-verify"),
    path("2fa/resend/", v.resend_view, name="2fa-resend"),
    path("2fa/setup/", v.setup_view, name="2fa-setup"),
    path("2fa/backup-codes/", v.backup_codes_view, name="2fa-backup-codes"),
]
