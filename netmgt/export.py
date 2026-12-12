import hashlib
import zipfile

import IPy
from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.db.models import Prefetch
from django.http import HttpResponse
from django.utils.timezone import now
from django.views.decorators.cache import cache_page
from django.views.decorators.http import condition

from .models import *


def create_soa(zone, ttl=None, serial=0):
	if not ttl:
		ttl = settings.NETMGT_DEFAULT_TTL

	refresh, retry, expiry, minimum = map(
		settings.NETMGT_SOA.get, ("refresh", "retry", "expiry", "minimum")
	)

	soa = "; zone: " + str(zone) + "\n"
	soa += "$TTL    " + str(ttl) + "\n"
	soa += f"@                  IN      SOA     {settings.NETMGT_DEFAULT_NAMESERVERS[0]}. {settings.NETMGT_HOSTMASTER}. ( {serial} {refresh} {retry} {expiry} {minimum} )\n"
	for ns in settings.NETMGT_DEFAULT_NAMESERVERS:
		soa += (
			"        "
			+ str(settings.NETMGT_DEFAULT_NAMESERVERS_TTL)
			+ "      IN      NS      "
			+ ns
			+ ".\n"
		)
	return soa


def generate_zone(zone, serial=0):
	out = create_soa(str(zone), zone.ttl, serial)
	out += "; devices\n"
	for address in zone.addresses.all():
		record_type = "A" if IPy.IP(address.ip).version() == 4 else "AAAA"
		ttl = f" {address.ttl}" if address.ttl else ""
		out += f"{address.name}.{zone}{ttl} IN {record_type} {address.ip}\n"

	for template in zone.templates.all():
		out += f"; template: {template}\n"
		for record in template.records.all():
			out += record.format(str(zone)) + "\n"

	out += "; records\n"
	for record in zone.records.all():
		out += str(record) + "\n"

	if zone.acme_challange:
		out += "; acme\n"
		out += f"_acme-challenge.{zone} IN TXT {zone.acme_challange}\n"
	return out


def generate_reverse_zone(reverse_zone, serial=0):
	out = create_soa(str(reverse_zone), None, serial)
	out += "; devices\n"
	for address in (
		Address.objects.prefetch_related("zone")
		.filter(reverse_zone=reverse_zone)
		.order_by("ip")
	):
		a = IPy.IP(address.ip)
		ttl = f" {address.ttl}" if address.ttl else ""
		if address.prefix_len > 24 and address.prefix_len < 32 and a.version() == 4:
			label = a.reverseName().split(".")[0]
			out += f"{label}.{reverse_zone}{ttl} IN PTR {address.name}.{address.zone}\n"
		else:
			out += f"{a.reverseName()}{ttl} IN PTR {address.name}.{address.zone}\n"

	return out


def get_cached_zone(zone, generate_function):
	tag = hashlib.sha224(generate_function(zone).encode("utf-8")).hexdigest()
	n = now()
	defaults = {
		"tag": tag,
		"value": generate_function(zone, n.strftime("%s")),
		"updated": n,
	}
	cache, created = CachedZone.objects.get_or_create(key=str(zone), defaults=defaults)
	if cache.tag != tag:
		cache.__dict__.update(**defaults)
		cache.save()
	return cache.value


def generate_zones():
	zones = {}
	for zone in Zone.objects.prefetch_related(
		Prefetch(
			"records", queryset=ZoneRecord.objects.order_by("name", "type", "value")
		),
		Prefetch("addresses", queryset=Address.objects.order_by("name", "prefix_len")),
		Prefetch("templates", queryset=Template.objects.order_by("name")),
		Prefetch(
			"templates__records",
			queryset=TemplateRecord.objects.order_by("name", "type", "value"),
		),
	).all():
		zones[str(zone)] = get_cached_zone(zone, generate_zone)

	for reverse_zone in Address.objects.values_list(
		"reverse_zone", flat=True
	).distinct():
		zones[str(reverse_zone)] = get_cached_zone(reverse_zone, generate_reverse_zone)

	return zones


def zone_filename(zone_name):
	return "zones/" + settings.NETMGT_EXPORT_PREFIX + "/" + zone_name + "zone"


def generate_bind_conf(zones):
	out = "# generated - do not modify\n"
	for zone in zones.keys():
		out += f'zone "{zone}" {{ type master; file "{zone_filename(zone)}"; }};\n'
	return out


def generate_nsd_conf(zones):
	out = "# generated - do not modify\n"
	for zone in zones.keys():
		out += "zone:\n"
		out += "\tname: " + zone + "\n"
		out += "\tzonefile: " + zone_filename(zone) + "\n\n"
	return out


def total_last_modified(request=None):
	# refresh caches:
	generate_zones()
	try:
		return CachedZone.objects.values_list("updated", flat=True).order_by(
			"-updated"
		)[0]
	except IndexError:
		return now()


def etag_last_modified(request=None):
	return "TS" + total_last_modified().strftime("%s")


@cache_page(60 * 2)
def text(request):
	if request.GET.get("token", False) != settings.NETMGT_DNS_TOKEN:
		raise PermissionDenied
	zones = generate_zones()
	response = HttpResponse(content_type="text/plain")
	response.write("\n\n".join(zones.values()))
	return response


@cache_page(60 * 2)
@condition(etag_func=etag_last_modified, last_modified_func=total_last_modified)
def export(request):
	if request.GET.get("token", False) != settings.NETMGT_DNS_TOKEN:
		raise PermissionDenied
	zones = generate_zones()
	response = HttpResponse(content_type="application/x-zip")
	response["Content-Disposition"] = "attachment; filename=zones.zip"
	z = zipfile.ZipFile(response, mode="w")
	for zone_name, zone in zones.items():
		filename = zone_filename(zone_name)
		try:
			last_modified = CachedZone.objects.values_list("updated", flat=True).get(
				key=zone_name
			)
		except ObjectDoesNotExist:
			last_modified = now()
		z.writestr(zipfile.ZipInfo(filename, date_time=last_modified.timetuple()), zone)
	last_modified = total_last_modified().timetuple()
	z.writestr(
		zipfile.ZipInfo(
			"zones/" + settings.NETMGT_EXPORT_PREFIX + "-bind.conf",
			date_time=last_modified,
		),
		generate_bind_conf(zones),
	)
	z.writestr(
		zipfile.ZipInfo(
			"zones/" + settings.NETMGT_EXPORT_PREFIX + "-nsd.conf",
			date_time=last_modified,
		),
		generate_nsd_conf(zones),
	)
	return response
