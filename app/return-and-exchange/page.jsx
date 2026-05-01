// app/jewellery-care/page.jsx
import InfoPage from "@/components/footer/InfoPage";

export default function ReturnAndExchange() {
    const phoneNumber = process.env.NEXT_PUBLIC_WHATSAPP_NUMBER;
  const message = encodeURIComponent('Hi Tvisaa!');
  const href = `https://wa.me/${phoneNumber}?text=${message}`;
    const Pages = [
        {
            eyebrow: "Customer Care",
            title: "Return and Exchange",
            intro: "At Tvisaa_for You, we maintain strict quality and hygiene standards for all our products.",
            sections: [
                {
                    heading: "No Returns / Exchanges",
                    list: [
                        "All sales are final. We do not offer returns or general exchanges."
                    ],
                },
                {
                    heading: "Damaged Items",
                    list: [
                        "We only offer exchanges in case the product is damaged during transit.",
                        "To request an exchange a complete unboxing video is required (from opening the package to clearly showing the defect)",
                        " The request must be raised within 24 hours of delivery"
                    ],
                },
                {
                    heading: "Exchange Conditions",
                    list: [
                        "Exchanges are subject to product availability",
                        "You may choose a product of equal or more value",
                        "If you select a higher-value item, the difference in amount will be payable"
                    ],
                },
                {
                    heading: "Cancellations",
                    list: [
                        "Orders can only be cancelled before they are shipped. Once shipped, cancellations are not possible."
                    ],
                },
                {
                    heading: "Important Note",
                    list: [
                        "We recommend recording an unboxing video for all orders, as it is required to process any damage-related claims."
                    ],
                },
                {
                    heading: "Contact Us",
                    list: [(<>
                        For any queries or to request an exchange, please reach out via{" "}
                        <a href={href} target="_blank" rel="noopener noreferrer" className="text-gray-600 hover:text-black underline underline-offset-4">
                            WhatsApp
                        </a>{" "} or email at: [Your Email Address]
                    </>
                    )],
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