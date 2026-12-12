import re

import idna
import IPy
from django import forms
from django.core.validators import validate_integer
from django.utils.encoding import smart_str as smart_text
from django.utils.translation import gettext_lazy as _

from .models import TemplateRecord, Zone, ZoneRecord

LABEL_PATTERN = re.compile(r"^(?!-)[A-Z0-9_-]+(?<!-)$", re.IGNORECASE)


def get_and_check_punicode(name):
	name = smart_text(name)

	if ".." in name or name.startswith("."):
		raise forms.ValidationError(_("Empty labels are not allowed."))

	try:
		return ".".join(
			label if label.isascii() else idna.encode(label, uts46=True).decode("ascii")
			for label in name.split(".")
		)
	except idna.IDNAError as e:
		raise forms.ValidationError(str(e))


def validate_labels(hostname, allow_wildcard):
	for i, label in enumerate(hostname.split(".")):
		if len(label) > 63:
			raise forms.ValidationError(
				_("The label '%(label)s' is too long (maximum is 63 characters).")
				% {"label": label}
			)
		if allow_wildcard and i == 0 and label == "*":
			continue
		if not LABEL_PATTERN.match(label):
			raise forms.ValidationError(
				_("Unallowed characters in label '%(label)s'.") % {"label": label}
			)


def full_domain_validator(hostname):
	hostname = smart_text(hostname)
	if not hostname:
		return
	if len(hostname) > 255:
		raise forms.ValidationError(
			_("The domain name cannot be composed of more than 255 characters.")
		)
	if hostname.endswith("."):
		hostname = hostname[:-1]
	validate_labels(hostname, allow_wildcard=False)


def record_name_validator(name):
	if not name:
		return
	if name.endswith("."):
		raise forms.ValidationError(_("Record name must be relative"))
	validate_labels(name, allow_wildcard=True)


def ip_version_validator(value, version, message):
	try:
		ip, v = IPy.parseAddress(value)
	except ValueError:
		raise forms.ValidationError(message)
	if v != version:
		raise forms.ValidationError(message)


class ZoneAdminForm(forms.ModelForm):
	def clean_name(self):
		name = self.cleaned_data.get("name", "").strip()
		name = get_and_check_punicode(name)
		full_domain_validator(name)
		if name[-1] == ".":
			raise forms.ValidationError("Zone name can't end with '.'")
		return name

	class Meta:
		model = Zone
		exclude = []


class RecordForm(forms.ModelForm):
	def clean_name(self):
		name = self.cleaned_data.get("name", "").strip()
		if not name:
			return ""
		name = get_and_check_punicode(name)
		record_name_validator(name)
		return name

	def clean_value(self):
		rtype = self.cleaned_data.get("type", None)
		value = self.cleaned_data.get("value", None)
		if rtype == "A":
			ip_version_validator(value, 4, "Need valid IPv4 Address for A record")
		elif rtype == "AAAA":
			ip_version_validator(value, 6, "Need valid IPv6 Address for AAAA record")
		elif rtype == "MX":
			values = value.split()
			if len(values) != 2:
				raise forms.ValidationError("Need priority and FQDN for MX record")
			prio, fqdn = values
			validate_integer(prio)
			if fqdn != ".":
				full_domain_validator(fqdn)
		elif rtype in ("CNAME", "NS", "PTR"):
			full_domain_validator(value)

		return value


class ZoneRecordForm(RecordForm):
	class Meta:
		model = ZoneRecord
		exclude = []


class TemplateRecordForm(RecordForm):
	class Meta:
		model = TemplateRecord
		exclude = []
