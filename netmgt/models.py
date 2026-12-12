import secrets

import IPy
from django.db import models

default_length = 250


class Template(models.Model):
	name = models.CharField(max_length=default_length, primary_key=True, unique=True)

	def __str__(self):
		return self.name


class Zone(models.Model):
	name = models.CharField(max_length=default_length, primary_key=True, unique=True)
	ttl = models.IntegerField(null=True, blank=True, verbose_name="TTL")
	templates = models.ManyToManyField(Template, blank=True)
	acme_challange = models.CharField(max_length=default_length, blank=True)
	acme_admin_token = models.CharField(max_length=default_length, blank=True)

	def __str__(self):
		return str(self.name) + "."

	def save(self, **kwargs):
		if not self.acme_admin_token:
			self.acme_admin_token = secrets.token_urlsafe(32)
		super().save(**kwargs)


class Record(models.Model):
	RECORD_TYPES = (
		("A", "A"),
		("AAAA", "AAAA"),
		("CAA", "CAA"),
		("CERT", "CERT"),
		("CNAME", "CNAME"),
		("DNSKEY", "DNSKEY"),
		("DS", "DS"),
		("DNSKEY", "DNSKEY"),
		("KEY", "KEY"),
		("LOC", "LOC"),
		("MX", "MX"),
		("NAPTR", "NAPTR"),
		("NS", "NS"),
		("NSEC", "NSEC"),
		("PTR", "PTR"),
		("RRSIG", "RRSIG"),
		("SPF", "SPF"),
		("SRV", "SRV"),
		("TXT", "TXT"),
	)

	name = models.CharField(max_length=default_length, blank=True)
	ttl = models.IntegerField(null=True, blank=True, verbose_name="TTL")
	type = models.CharField(max_length=8, choices=RECORD_TYPES)
	value = models.TextField()

	class Meta:
		abstract = True

	def format(self, zone):
		v = self.value
		if self.type in ("TXT", "SPF"):
			v = self._chunk_txt(v)
		ttl = (" " + str(self.ttl)) if self.ttl else ""
		return (
			(self.name + "." if self.name else "")
			+ zone
			+ ttl
			+ " IN "
			+ self.type
			+ " "
			+ v
		)

	def _chunk_txt(self, value):
		"""Chunk a TXT/SPF value per RFC 1035 (max 256 characters per DNS string)."""
		inner = value.strip('"')
		chunks = [inner[i : i + 253] for i in range(0, len(inner), 253)]
		return " ".join('"' + c + '"' for c in chunks)

	def __str__(self):
		return self.format("")


class ZoneRecord(Record):
	zone = models.ForeignKey(Zone, on_delete=models.CASCADE, related_name="records")

	def __str__(self):
		return self.format(str(self.zone))


class TemplateRecord(Record):
	template = models.ForeignKey(
		Template, on_delete=models.CASCADE, related_name="records"
	)


class OperatingSystem(models.Model):
	name = models.CharField(max_length=default_length, primary_key=True, unique=True)

	def __str__(self):
		return self.name


class DeviceType(models.Model):
	name = models.CharField(max_length=default_length, primary_key=True, unique=True)

	def __str__(self):
		return self.name


class Contact(models.Model):
	nick = models.CharField(max_length=default_length, primary_key=True, unique=True)
	name = models.CharField(max_length=default_length)
	email = models.EmailField()

	def __str__(self):
		return self.nick


class Device(models.Model):
	name = models.CharField(max_length=default_length)
	contact = models.ForeignKey(Contact, on_delete=models.PROTECT)
	type = models.ForeignKey(DeviceType, on_delete=models.PROTECT)
	os = models.ForeignKey(
		OperatingSystem, verbose_name="Operating System", on_delete=models.PROTECT
	)
	info = models.CharField(max_length=default_length, blank=True)

	def __str__(self):
		return self.name


class Address(models.Model):
	device = models.ForeignKey(
		Device, on_delete=models.CASCADE, related_name="addresses"
	)
	ip = models.GenericIPAddressField()
	prefix_len = models.IntegerField(verbose_name="Prefix Length")
	name = models.CharField(max_length=default_length)
	ttl = models.IntegerField(null=True, blank=True, verbose_name="TTL")
	zone = models.ForeignKey(Zone, on_delete=models.CASCADE, related_name="addresses")
	reverse_zone = models.CharField(max_length=default_length)

	def save(self, *args, **kwargs):
		a = IPy.IP(self.ip)
		prefix_len = self.prefix_len
		if a.version() == 4 and self.prefix_len < 24:
			# RFC 2317 is an ugly hack which only works for sub-/24 e.g. not
			# for /23. Do not use it. Let's fix it to 24
			prefix_len = 24

		self.reverse_zone = IPy.IP(self.ip).make_net(prefix_len).reverseName()
		super(Address, self).save(*args, **kwargs)

	def subnet(self):
		"Returns the Subnet"
		return str(IPy.IP(self.ip).make_net(self.prefix_len))

	def __str__(self):
		return self.ip + "/" + str(self.prefix_len)


class CachedZone(models.Model):
	key = models.CharField(max_length=default_length, primary_key=True, unique=True)
	tag = models.CharField(max_length=default_length)
	value = models.TextField(max_length=default_length)
	updated = models.DateTimeField()

	def __str__(self):
		return self.updated.strftime("%s") + ": " + self.key
