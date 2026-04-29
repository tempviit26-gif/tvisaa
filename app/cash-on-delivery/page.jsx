// app/cash-on-delivery/page.jsx
import InfoPage from "@/components/footer/InfoPage";

export default function CashOnDeliveryPage() {
  const Pages = [
    {
      eyebrow: "Shipping",
      title: "Cash on Delivery",
      intro: "At Tvisaa_for You, we offer Cash on Delivery (COD) as a convenient payment option.",
      sections:
        [
          {
            heading: "COD Charges",
            list: [
              "A convenience fee of ₹99 is applicable on all COD orders.",
              "This fee is non-refundable."
            ]
          },
          {
            heading: "Order Confirmation",
            list: [
              "COD orders may be subject to confirmation via WhatsApp or call before dispatch."
            ]
          },
          {
            heading: "Order Processing",
            list: [
              "COD orders are processed after confirmation (where applicable) and may take slightly longer than prepaid orders."
            ]
          },
          {
            heading: "Delivery",
            list: [
              "Customers are requested to be available to receive their order at the time of delivery."
            ]
          },
          {
            heading: "Exchanges",
            list: [
              "COD orders are eligible for exchange as per our Return & Exchange Policy. We do not offer returns."
            ]
          },
          {
            heading: "Policy Note",
            list: [
              "The COD fee helps us ensure secure order processing and a reliable delivery experience."
            ]
          },
          {
            heading: "Contact Us",
            list: [
              "For any queries, please reach out to us via WhatsApp or email at: [Your Email Address]"

            ]
          }
        ]
    }
  ]
  return (
    <InfoPage
      pages={Pages}
    />
  );
}