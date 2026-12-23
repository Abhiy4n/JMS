from django.urls import reverse
from rest_framework.test import APITestCase

from .models import BusinessSource, Customer, User


class BusinessSourceCustomerLinkTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="team@example.com",
            name="Team member",
            password="test-password-123",
        )
        self.client.force_authenticate(user=self.user)
        self.admin = User.objects.create_superuser(
            email="source-admin@example.com",
            name="Source admin",
            password="test-pass",
        )

    def test_creating_source_also_creates_its_first_customer(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            reverse("business-source-list"),
            {
                "name": "Walk-in Customer",
                "market_segment": "Retail",
                "phone": "9800000000",
                "address": "Kathmandu",
                "channel_type": BusinessSource.ChannelType.DIRECT,
                "first_customer": {
                    "name": "Asha Rai",
                    "phone": "9800000000",
                    "email": "asha@example.com",
                },
            },
            format="json",
        )
        self.client.force_authenticate(user=self.user)

        self.assertEqual(response.status_code, 201, response.data)
        source = BusinessSource.objects.get(name="Walk-in Customer")
        customer = Customer.objects.get(name="Asha Rai")
        self.assertEqual(customer.business_source, source)
        self.assertEqual(response.data["customer_count"], 2)  # Source entry and explicitly supplied contact.
        self.assertEqual(source.created_by, self.admin)

    def test_customer_creation_updates_source_count_and_detail_list(self):
        source = BusinessSource.objects.create(
            name="Facebook",
            channel_type=BusinessSource.ChannelType.MARKETING,
            created_by=self.user,
        )

        response = self.client.post(
            reverse("customer-list"),
            {
                "name": "Bikash Thapa",
                "phone": "9811111111",
                "email": "bikash@example.com",
                "business_source": source.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        source_response = self.client.get(reverse("business-source-list"))
        self.assertEqual(source_response.status_code, 200)
        self.assertEqual(source_response.data[0]["customer_count"], 1)

        customer_response = self.client.get(
            reverse("customer-list"), {"business_source": source.id}
        )
        self.assertEqual(customer_response.status_code, 200)
        self.assertEqual(len(customer_response.data), 1)
        self.assertEqual(customer_response.data[0]["source_name"], "Facebook")

    def test_customer_creation_can_create_a_new_source_category(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            reverse("customer-list"),
            {
                "name": "Mina Karki",
                "phone": "9822222222",
                "new_business_source": {
                    "name": "Instagram Campaign",
                    "market_segment": "Social media",
                    "phone": "9800000000",
                    "channel_type": BusinessSource.ChannelType.MARKETING,
                    "description": "Customers from the spring campaign",
                },
            },
            format="json",
        )
        self.client.force_authenticate(user=self.user)

        self.assertEqual(response.status_code, 201, response.data)
        customer = Customer.objects.get(name="Mina Karki")
        self.assertEqual(customer.business_source.name, "Instagram Campaign")
        self.assertEqual(customer.business_source.created_by, self.admin)

    def test_customer_creation_no_longer_requires_a_source(self):
        response = self.client.post(
            reverse("customer-list"),
            {"name": "No Source Customer"},
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        customer = Customer.objects.get(name="No Source Customer")
        self.assertIsNone(customer.business_source)
        self.assertEqual(customer.customer_type, Customer.Type.INDIVIDUAL)

    def test_customer_api_rejects_invalid_phone_and_email(self):
        source = BusinessSource.objects.create(
            name="Website",
            channel_type=BusinessSource.ChannelType.MARKETING,
            created_by=self.user,
        )

        for payload in (
            {"phone": "98abc1234", "email": "valid@gmail.com"},
            {"phone": "9812345678", "email": "person@gshs.cam"},
        ):
            with self.subTest(payload=payload):
                response = self.client.post(
                    reverse("customer-list"),
                    {"name": "Invalid Contact", "business_source": source.id, **payload},
                    format="json",
                )

                self.assertEqual(response.status_code, 400, response.data)
                self.assertFalse(Customer.objects.filter(name="Invalid Contact").exists())

    def test_business_source_api_applies_same_contact_validation(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            reverse("business-source-list"),
            {
                "name": "Invalid Source Contact",
                "channel_type": BusinessSource.ChannelType.DIRECT,
                "address": "Kathmandu",
                "first_customer": {
                    "name": "Invalid Contact",
                    "phone": "12345678",
                    "email": "person@gmail.com",
                },
            },
            format="json",
        )
        self.client.force_authenticate(user=self.user)

        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(BusinessSource.objects.filter(name="Invalid Source Contact").exists())

    def test_customer_api_accepts_nepal_email_domain(self):
        source = BusinessSource.objects.create(
            name="Referral",
            channel_type=BusinessSource.ChannelType.REFERRAL,
            created_by=self.user,
        )

        response = self.client.post(
            reverse("customer-list"),
            {
                "name": "Valid Contact",
                "phone": "981234567",
                "email": "person@gmail.com.np",
                "business_source": source.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
