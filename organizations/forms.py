from django import forms


class TenantModelForm(forms.ModelForm):
    """ModelForm for tenant models (see organizations.models.TenantModel).

    The organization is never a form field: the view passes it in, it is
    set on the instance, and it limits the choices of related fields.
    """

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.organization = organization
        if organization is not None and self.instance.organization_id is None:
            self.instance.organization = organization
        for field in self.fields.values():
            queryset = getattr(field, "queryset", None)
            if queryset is not None and hasattr(queryset, "for_organization"):
                field.queryset = queryset.for_organization(organization)

    def _get_validation_exclusions(self):
        # organization is not a form field, so Django would skip every
        # constraint that involves it (names are unique per organization).
        exclude = set(super()._get_validation_exclusions())
        exclude.discard("organization")
        return exclude