import pytest
from django.forms import ValidationError

from netmgt.forms import TemplateRecordForm, ZoneAdminForm, ZoneRecordForm
from netmgt.tests.factories import TemplateFactory, ZoneFactory


@pytest.mark.parametrize(
	"name, expected_name, expected_error",
	(
		("", "", "This field is required."),
		(".", "", "Empty labels are not allowed."),
		("example.com", "example.com", None),
		("grün.example", "xn--grn-ioa.example", None),
		("Hauptstraße.example", "xn--hauptstrae-e4a.example", None),
		("example.com.", "", "Zone name can't end with '.'"),
		("la la", "", "Unallowed characters in label 'la la'."),
		("a" * 63, "a" * 63, None),
		(
			"a" * 64,
			"",
			"The label '" + "a" * 64 + "' is too long (maximum is 63 characters).",
		),
	),
)
@pytest.mark.django_db
def test_zone_name_validation(name, expected_name, expected_error):
	form = ZoneAdminForm(data={"name": name})
	if expected_error:
		assert form.is_valid() == False
		assert form.errors == {"name": [expected_error]}
	else:
		assert form.is_valid() == True, form.errors
		assert form.cleaned_data["name"] == expected_name


@pytest.mark.parametrize(
	"name, expected_name, expected_error",
	(
		("", "", None),
		("www", "www", None),
		("www.", "", "Record name must be relative"),
		("www.foo", "www.foo", None),
		("www.foo.", "", "Record name must be relative"),
		("*", "*", None),
		("*.sub.bla", "*.sub.bla", None),
		("bla.*.what", "", "Unallowed characters in label '*'."),
		("www..foo", "", "Empty labels are not allowed."),
		("-minus", "", "Unallowed characters in label '-minus'."),
		("some-thing", "some-thing", None),
		("not-ok-", "", "Unallowed characters in label 'not-ok-'."),
		("hi ho", "", "Unallowed characters in label 'hi ho'."),
		("a" * 63, "a" * 63, None),
		(
			"a" * 64,
			"",
			"The label '" + "a" * 64 + "' is too long (maximum is 63 characters).",
		),
		("ü" * 57, "xn--tda" + "a" * 56, None),
		("ü" * 58, "", "Label too long"),
		("_acme-challenge", "_acme-challenge", None),
		("_sip._tcp", "_sip._tcp", None),
		("selector1._domainkey", "selector1._domainkey", None),
		("grüzi", "xn--grzi-1ra", None),
		("ümlauts.jünicode", "xn--mlauts-2ya.xn--jnicode-n2a", None),
	),
)
@pytest.mark.parametrize("form_class", (ZoneRecordForm, TemplateRecordForm))
@pytest.mark.django_db
def test_recordform_name_validation(form_class, name, expected_name, expected_error):
	zone = ZoneFactory()
	template = TemplateFactory()

	# We can pass both zone and template, depending on the form the other is ignored
	form = form_class(
		data={
			"zone": zone,
			"template": template,
			"name": name,
			"type": "A",
			"value": "127.0.0.1",
		}
	)

	if expected_error:
		assert form.is_valid() == False
		assert form.errors == {"name": [expected_error]}
	else:
		assert form.is_valid() == True, form.errors
		assert form.cleaned_data["name"] == expected_name


@pytest.mark.parametrize(
	"type, value, expected_error",
	(
		("A", "127.0.0.1", None),
		("AAAA", "::1", None),
		("A", "::1", "Need valid IPv4 Address for A record"),
		("AAAA", "127.0.0.1", "Need valid IPv6 Address for AAAA record"),
		("MX", "10 mail", None),
		("MX", "10 mx.example.com.", None),
		("MX", "0 .", None),
		("MX", "garbage", "Need priority and FQDN for MX record"),
		("MX", "a b", "Enter a valid integer."),
		("CNAME", "www", None),
		("CNAME", "www.example.com.", None),
		("CNAME", "no good", "Unallowed characters in label 'no good'."),
	),
)
@pytest.mark.parametrize("form_class", (ZoneRecordForm, TemplateRecordForm))
@pytest.mark.django_db
def test_recordform_record_validation(form_class, type, value, expected_error):
	zone = ZoneFactory()
	template = TemplateFactory()

	form = form_class(
		data={
			"zone": zone,
			"template": template,
			"name": "foo",
			"type": type,
			"value": value,
		}
	)

	if expected_error:
		assert form.is_valid() == False
		assert form.errors == {"value": [expected_error]}
	else:
		assert form.is_valid() == True, form.errors
