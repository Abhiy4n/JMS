from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from pledges.bs_dates import ad_to_bs
from pledges.models import nepal_today

from .models import BusinessSource, Customer, User


class PerUserDataIsolationTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner-isolation@example.com",
            name="Owner",
            password="test-password-123",
        )
        self.other = User.objects.create_user(
            email="other-isolation@example.com",
            name="Other",
            password="test-password-123",
        )
        self.client.force_authenticate(self.owner)
        source_response = self.client.post(
            reverse("business-source-list"),
            {
                "name": "Shared-looking source name",
                "source_type": "INDIVIDUAL",
                "phone": "9800000000",
                "address": "Kathmandu",
            },
            format="json",
        )
        self.assertEqual(source_response.status_code, 201, source_response.data)
        self.source = BusinessSource.objects.get(pk=source_response.data["id"])
        self.customer = Customer.objects.create(
            name="Owner customer",
            business_source=self.source,
            created_by=self.owner,
        )

    def create_owner_records(self):
        bill_response = self.client.post(
            reverse("bill-list"),
            {
                "bill_number": "OWNER-BILL-1",
                "customer": self.customer.pk,
                "bill_date": timezone.localdate().isoformat(),
                "items": [
                    {
                        "item_name": "Gold ring",
                        "material": "GOLD",
                        "rate_unit": "item",
                        "quantity": "1.000",
                        "gross_weight": "1.000",
                        "stone_weight": "0.000",
                        "purity": "22.000",
                        "rate": "1000.00",
                    },
                ],
            },
            format="json",
        )
        self.assertEqual(bill_response.status_code, 201, bill_response.data)

        credit_response = self.client.post(
            reverse("credit-list"),
            {
                "customer": self.customer.pk,
                "credit_date": timezone.localdate().isoformat(),
                "principal_amount": "1000.00",
            },
            format="json",
        )
        self.assertEqual(credit_response.status_code, 201, credit_response.data)

        pledge_response = self.client.post(
            reverse("pledge-list"),
            {
                "customer": self.customer.pk,
                "business_source_id": self.source.pk,
                "pledge_date": ad_to_bs(nepal_today()),
                "principal_amount": "10000.00",
                "items": [
                    {
                        "particulars": "Gold ring",
                        "weight": "1.000",
                        "unit": "GRAM",
                        "ghat": "",
                        "jor": "1",
                    },
                ],
            },
            format="json",
        )
        self.assertEqual(pledge_response.status_code, 201, pledge_response.data)

        folio_response = self.client.post(
            reverse("customer-bhaka-patra-list", args=[self.customer.pk]),
            {"reference": "OWNER-BP-1", "principal_amount": "50.00"},
            format="json",
        )
        self.assertEqual(folio_response.status_code, 201, folio_response.data)
        return {
            "bill": bill_response.data["id"],
            "credit": credit_response.data["id"],
            "pledge": pledge_response.data["id"],
        }

    def test_new_account_sees_no_business_records_owned_by_another_user(self):
        records = self.create_owner_records()

        self.client.force_authenticate(self.other)
        for route in ("business-source-list", "customer-list", "bill-list", "credit-list", "pledge-list"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data, [])

        self.assertEqual(
            self.client.get(reverse("business-source-summary")).data,
            {"total_sources": 0, "total_linked_customers": 0},
        )
        self.assertEqual(
            self.client.get(reverse("customer-bhaka-patra-summary")).data,
            {"total_rakha_patra": 0, "total_amount": "0.00"},
        )
        self.assertEqual(
            [row["customer_count"] for row in self.client.get(reverse("customer-type-list")).data],
            [0, 0, 0],
        )
        for route, object_id in (
            ("business-source-detail", self.source.pk),
            ("customer-detail", self.customer.pk),
            ("bill-detail", records["bill"]),
            ("credit-detail", records["credit"]),
            ("pledge-detail", records["pledge"]),
        ):
            with self.subTest(route=route):
                self.assertEqual(
                    self.client.get(reverse(route, args=[object_id])).status_code,
                    404,
                )
        self.assertEqual(
            self.client.get(reverse("customer-account", args=[self.customer.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("business-source-account", args=[self.source.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("pledge-payment-list", args=[records["pledge"]])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("customer-bhaka-patra-list", args=[self.customer.pk]),
            ).status_code,
            404,
        )

        same_name = self.client.post(
            reverse("business-source-list"),
            {
                "name": "Shared-looking source name",
                "source_type": "INDIVIDUAL",
                "phone": "9811111111",
                "address": "Patan",
            },
            format="json",
        )
        self.assertEqual(same_name.status_code, 201, same_name.data)

    def test_related_ids_from_another_account_cannot_be_used(self):
        self.client.force_authenticate(self.other)
        customer_response = self.client.post(
            reverse("customer-list"),
            {"name": "Foreign source customer", "business_source": self.source.pk},
            format="json",
        )
        self.assertEqual(customer_response.status_code, 400, customer_response.data)
        self.assertEqual(
            self.client.get(reverse("bill-list"), {"customer": self.customer.pk}).status_code,
            400,
        )
        self.assertEqual(
            self.client.get(reverse("pledge-list"), {"customer": self.customer.pk}).status_code,
            400,
        )

        bill_response = self.client.post(
            reverse("bill-list"),
            {
                "bill_number": "FOREIGN-BILL",
                "customer": self.customer.pk,
                "items": [{"item_name": "Ring", "rate_unit": "item", "quantity": "1", "rate": "10"}],
            },
            format="json",
        )
        self.assertEqual(bill_response.status_code, 400, bill_response.data)

        credit_response = self.client.post(
            reverse("credit-list"),
            {"customer": self.customer.pk, "principal_amount": "1000.00"},
            format="json",
        )
        self.assertEqual(credit_response.status_code, 400, credit_response.data)

        pledge_response = self.client.post(
            reverse("pledge-list"),
            {
                "customer": self.customer.pk,
                "business_source_id": self.source.pk,
                "pledge_date": ad_to_bs(nepal_today()),
                "principal_amount": "10000.00",
                "items": [
                    {
                        "particulars": "Gold ring",
                        "weight": "1.000",
                        "unit": "GRAM",
                        "ghat": "",
                        "jor": "1",
                    },
                ],
            },
            format="json",
        )
        self.assertEqual(pledge_response.status_code, 400, pledge_response.data)
