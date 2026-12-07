from django.contrib import admin

from .models import ModuleDefinition, ModuleDependency, SchoolModule, SchoolAppPreference


class ModuleDependencyInline(admin.TabularInline):
    model = ModuleDependency
    fk_name = "module"
    extra = 0


@admin.register(ModuleDefinition)
class ModuleDefinitionAdmin(admin.ModelAdmin):
    list_display = (
        "name", "key", "category", "version", "is_core",
        "is_listed", "is_paid", "requires_subscription",
    )
    list_filter = ("category", "is_core", "is_listed", "is_paid", "requires_subscription")
    search_fields = ("name", "key", "app_label", "description")
    prepopulated_fields = {"key": ("name",)}
    inlines = (ModuleDependencyInline,)
    fieldsets = (
        ("Application identity", {"fields": ("name", "key", "tagline", "description", "icon", "category", "version", "app_label")}),
        ("Publisher and help", {"fields": ("publisher", "publisher_url", "documentation_url", "support_url", "features")}),
        ("Catalogue and commercial rules", {"fields": ("is_core", "is_listed", "is_featured", "is_paid", "requires_subscription", "sort_order", "navigation")}),
    )


@admin.register(SchoolModule)
class SchoolModuleAdmin(admin.ModelAdmin):
    list_display = (
        "school", "module", "is_installed", "is_enabled", "allowed_roles", "entitlement_status",
        "subscription_expires_at", "last_verified_at",
    )
    list_filter = ("is_installed", "is_enabled", "entitlement_status", "module")
    search_fields = ("school__name", "module__name", "subscription_reference")
    readonly_fields = ("created_at", "updated_at", "installed_at", "enabled_at")


@admin.register(SchoolAppPreference)
class SchoolAppPreferenceAdmin(admin.ModelAdmin):
    list_display = ("school", "user", "module", "sort_order", "updated_at")
    list_filter = ("school",)
    search_fields = ("school__name", "user__username", "module__name")
    readonly_fields = ("updated_at",)
