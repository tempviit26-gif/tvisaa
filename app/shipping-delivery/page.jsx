// app/shipping-delivery/page.jsx
import InfoPage from "@/components/footer/InfoPage";

export default function ShippingDeliveryPage() {
  const Pages = [
    {
      eyebrow:"Customer Care",
      title:"Shipping & Delivery",
      intro:"We aim to deliver your order as quickly and safely as possible.",
      sections:[
        {
          list: [
            "Orders are processed within 1–2 business days",
            "Delivery typically takes 3–7 business days, depending on your location",
            "You will receive a tracking link once your order is shipped",
            "We ensure every piece is carefully packaged to reach you in perfect condition.",
          ],
        },
      ]
    },
    {
      // eyebrow:"Shipping",
      title:"Tracking",
      intro:"Once your order is shipped, you will receive a tracking link via email or WhatsApp.",
      sections:[
        {
          paragraphs: [
            "Use the tracking link shared with you after dispatch to monitor your delivery status.",
            "If you have not received your tracking details yet, please allow 1–2 business days for order processing.",
          ],
        },
      ]
    }
  ]
  return (
    <InfoPage
      
      pages={Pages}
    
    />
  );
}