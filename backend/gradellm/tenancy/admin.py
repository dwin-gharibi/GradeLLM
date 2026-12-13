from django import forms
from django.contrib import admin

from gradellm.tenancy.models import PlatformAccess


class PlatformAccessForm(forms.ModelForm):
    class Meta:
        model = PlatformAccess
        fields = PlatformAccess.OPTIONS
        help_texts = {
            "password_login": (
                "Turning this off blocks password sign-in, token refresh, public registration, "
                "password changes and password resets. Existing access tokens stay valid "
                "until they expire."
            ),
            "key_login": (
                "Show or hide the API key option in the console. Integrations can still use "
                "their API keys."
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, enabled in PlatformAccess.defaults().items():
            default = "enabled" if enabled else "disabled"
            self.fields[name].widget.choices = [
                ("unknown", f"Inherit deployment default ({default})"),
                ("true", "Enabled"),
                ("false", "Disabled"),
            ]


@admin.register(PlatformAccess)
class PlatformAccessAdmin(admin.ModelAdmin):
    form = PlatformAccessForm
    fieldsets = (
        (
            "All workspaces",
            {
                "description": (
                    "Changes apply immediately across this deployment. Django admin sign-in "
                    "is independent. To follow the environment again, choose Inherit."
                ),
                "fields": ("password_login", "registration", "password_reset", "key_login"),
            },
        ),
    )

    def has_module_permission(self, request):
        return self.has_change_permission(request)

    def has_view_permission(self, request, obj=None):
        return self.has_change_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return request.user.is_staff and request.user.has_perm("tenancy.change_platformaccess")

    def has_add_permission(self, request):
        return request.user.is_superuser and not PlatformAccess.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
