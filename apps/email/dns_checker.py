"""DNS checker for SPF, DKIM, DMARC verification."""
import logging
from dataclasses import dataclass
from typing import List, Optional, Dict, Any

import dns.resolver
import dns.exception

logger = logging.getLogger(__name__)


@dataclass
class DNSRecord:
    """DNS record result."""
    type: str
    name: str
    value: str
    status: str  # pass, fail, warn, missing


@dataclass
class DNSCheckResult:
    """Complete DNS check result for a domain."""
    domain: str
    spf: DNSRecord
    dkim: List[DNSRecord]
    dmarc: DNSRecord
    overall_status: str  # pass, fail, warn
    recommendations: List[str]
    records_to_apply: List[str]


class DNSChecker:
    """Checks SPF, DKIM, DMARC records for a domain."""

    def __init__(self, domain: str = "daimoarc.com"):
        self.domain = domain
        self.resolver = dns.resolver.Resolver()
        self.resolver.timeout = 10
        self.resolver.lifetime = 10

    def check_all(self) -> DNSCheckResult:
        """Run all DNS checks."""
        spf = self._check_spf()
        dkim = self._check_dkim()
        dmarc = self._check_dmarc()

        overall = self._determine_overall(spf, dkim, dmarc)
        recommendations = self._generate_recommendations(spf, dkim, dmarc)
        records_to_apply = self._generate_records_to_apply(spf, dkim, dmarc)

        return DNSCheckResult(
            domain=self.domain,
            spf=spf,
            dkim=dkim,
            dmarc=dmarc,
            overall_status=overall,
            recommendations=recommendations,
            records_to_apply=records_to_apply,
        )

    def _check_spf(self) -> DNSRecord:
        """Check SPF record."""
        try:
            answers = self.resolver.resolve(self.domain, "TXT")
            for rdata in answers:
                txt = "".join(s.decode() if isinstance(s, bytes) else s for s in rdata.strings)
                if txt.startswith("v=spf1"):
                    # Check if it includes our sending IPs/hosts
                    if "include:" in txt or "ip4:" in txt or "a" in txt or "mx" in txt:
                        return DNSRecord(
                            type="SPF",
                            name=self.domain,
                            value=txt,
                            status="pass",
                        )
                    return DNSRecord(
                        type="SPF",
                        name=self.domain,
                        value=txt,
                        status="warn",
                    )
            # No SPF found
            return DNSRecord(
                type="SPF",
                name=self.domain,
                value="",
                status="missing",
            )
        except dns.exception.DNSException as e:
            logger.warning(f"SPF check failed: {e}")
            return DNSRecord(
                type="SPF",
                name=self.domain,
                value="",
                status="fail",
            )

    def _check_dkim(self) -> List[DNSRecord]:
        """Check DKIM records (common selectors)."""
        selectors = [
            "default", "google", "k1", "k2", "dkim", "mail",
            "selector1", "selector2", "s1", "s2", "hostinger",
        ]

        records = []
        for selector in selectors:
            try:
                name = f"{selector}._domainkey.{self.domain}"
                answers = self.resolver.resolve(name, "TXT")
                for rdata in answers:
                    txt = "".join(s.decode() if isinstance(s, bytes) else s for s in rdata.strings)
                    if "v=DKIM1" in txt or "p=" in txt:
                        records.append(DNSRecord(
                            type="DKIM",
                            name=name,
                            value=txt[:100] + "..." if len(txt) > 100 else txt,
                            status="pass",
                        ))
                        break
            except dns.exception.DNSException:
                continue

        if not records:
            # Return one missing record as placeholder
            records.append(DNSRecord(
                type="DKIM",
                name=f"selector._domainkey.{self.domain}",
                value="",
                status="missing",
            ))

        return records

    def _check_dmarc(self) -> DNSRecord:
        """Check DMARC record."""
        try:
            name = f"_dmarc.{self.domain}"
            answers = self.resolver.resolve(name, "TXT")
            for rdata in answers:
                txt = "".join(s.decode() if isinstance(s, bytes) else s for s in rdata.strings)
                if txt.startswith("v=DMARC1"):
                    # Parse policy
                    if "p=none" in txt:
                        status = "warn"  # p=none is monitoring only
                    elif "p=quarantine" in txt:
                        status = "pass"
                    elif "p=reject" in txt:
                        status = "pass"
                    else:
                        status = "warn"

                    # Check for reporting
                    if "rua=" not in txt:
                        status = "warn"

                    return DNSRecord(
                        type="DMARC",
                        name=name,
                        value=txt,
                        status=status,
                    )
            return DNSRecord(
                type="DMARC",
                name=name,
                value="",
                status="missing",
            )
        except dns.exception.DNSException as e:
            logger.warning(f"DMARC check failed: {e}")
            return DNSRecord(
                type="DMARC",
                name=f"_dmarc.{self.domain}",
                value="",
                status="fail",
            )

    def _determine_overall(self, spf: DNSRecord, dkim: List[DNSRecord], dmarc: DNSRecord) -> str:
        """Determine overall status."""
        if spf.status == "missing" or dmarc.status == "missing":
            return "fail"
        if spf.status == "fail" or dmarc.status == "fail":
            return "fail"
        if spf.status == "warn" or dmarc.status == "warn":
            return "warn"
        if all(r.status == "missing" for r in dkim):
            return "warn"
        return "pass"

    def _generate_recommendations(
        self,
        spf: DNSRecord,
        dkim: List[DNSRecord],
        dmarc: DNSRecord,
    ) -> List[str]:
        """Generate human-readable recommendations."""
        recs = []

        if spf.status == "missing":
            recs.append(
                f"ADD SPF record for {self.domain}: "
                'v=spf1 include:_spf.hostinger.com include:_spf.google.com ~all'
            )
        elif spf.status == "warn":
            recs.append(
                f"REVIEW SPF record: ensure it includes all sending sources (Hostinger, Google, etc.)"
            )

        if all(r.status == "missing" for r in dkim):
            recs.append(
                f"ADD DKIM record: generate DKIM keys in your mail provider (Hostinger/Google) "
                f"and add TXT record at selector._domainkey.{self.domain}"
            )

        if dmarc.status == "missing":
            recs.append(
                f"ADD DMARC record at _dmarc.{self.domain}: "
                'v=DMARC1; p=none; rua=mailto:contact@daimoarc.com; ruf=mailto:contact@daimoarc.com; sp=none; adkim=r; aspf=r'
            )
        elif dmarc.status == "warn":
            if "p=none" in dmarc.value:
                recs.append(
                    f"DMARC is in monitoring mode (p=none). Consider moving to p=quarantine after verifying alignment."
                )
            if "rua=" not in dmarc.value:
                recs.append(
                    f"DMARC missing aggregate reporting (rua=). Add: rua=mailto:contact@daimoarc.com"
                )

        return recs

    def _generate_records_to_apply(
        self,
        spf: DNSRecord,
        dkim: List[DNSRecord],
        dmarc: DNSRecord,
    ) -> List[str]:
        """Generate exact DNS records to apply at provider."""
        records = []

        if spf.status in ["missing", "warn"]:
            records.append(
                f"Type: TXT | Name: @ | Value: v=spf1 include:_spf.hostinger.com include:_spf.google.com ~all | TTL: 3600"
            )

        if all(r.status == "missing" for r in dkim):
            records.append(
                f"Type: TXT | Name: default._domainkey | Value: v=DKIM1; k=rsa; p=YOUR_PUBLIC_KEY_HERE | TTL: 3600"
            )
            records.append(
                f"^ Generate DKIM key pair in Hostinger/Google Workspace first, then add public key above"
            )

        if dmarc.status in ["missing", "warn"]:
            records.append(
                f"Type: TXT | Name: _dmarc | Value: v=DMARC1; p=none; rua=mailto:contact@daimoarc.com; ruf=mailto:contact@daimoarc.com; sp=none; adkim=r; aspf=r | TTL: 3600"
            )

        return records


def check_domain_dns(domain: str = "daimoarc.com") -> DNSCheckResult:
    """Convenience function to check DNS for a domain."""
    checker = DNSChecker(domain)
    return checker.check_all()


def print_dns_report(result: DNSCheckResult):
    """Print formatted DNS report."""
    print(f"\n{'='*60}")
    print(f"DNS CHECK REPORT FOR {result.domain}")
    print(f"{'='*60}")

    # SPF
    print(f"\n📧 SPF: {result.spf.status.upper()}")
    if result.spf.value:
        print(f"   Record: {result.spf.value}")
    else:
        print(f"   No SPF record found")

    # DKIM
    print(f"\n🔐 DKIM:")
    for r in result.dkim:
        print(f"   {r.name}: {r.status.upper()}")
        if r.value:
            print(f"   Value: {r.value}")

    # DMARC
    print(f"\n🛡️  DMARC: {result.dmarc.status.upper()}")
    if result.dmarc.value:
        print(f"   Record: {result.dmarc.value}")
    else:
        print(f"   No DMARC record found")

    # Overall
    status_emoji = {"pass": "✅", "warn": "⚠️", "fail": "❌"}
    print(f"\n📊 OVERALL: {status_emoji.get(result.overall_status, '?')} {result.overall_status.upper()}")

    # Recommendations
    if result.recommendations:
        print(f"\n📋 RECOMMENDATIONS:")
        for i, rec in enumerate(result.recommendations, 1):
            print(f"   {i}. {rec}")

    # Records to apply
    if result.records_to_apply:
        print(f"\n📝 RECORDS TO APPLY AT DNS PROVIDER:")
        for i, rec in enumerate(result.records_to_apply, 1):
            print(f"   {i}. {rec}")

    print(f"\n{'='*60}\n")