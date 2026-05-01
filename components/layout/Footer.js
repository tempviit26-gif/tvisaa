import Link from "next/link";
import Image from "next/image";
import { FaInstagram, FaPinterest, FaWhatsapp } from "react-icons/fa";

export default function Footer() {
  const phoneNumber = process.env.NEXT_PUBLIC_WHATSAPP_NUMBER ;
    const message = encodeURIComponent('Hi Tvisaa!');
    const whatsupHref = `https://wa.me/${phoneNumber}?text=${message}`;
  return (

    <footer className="bg-[#FAF7F2] text-[#2F2A24] border-t border-[#E8DED0]">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-12 sm:py-16 lg:py-24">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-12 lg:gap-20">

          {/* Left: Brand */}
          <div className="max-w-lg">
            <Image
              src="/images/logo.png"
              alt="Tvisaa_for You"
              width={200}
              height={80}
              className="mb-6 sm:mb-8 w-20 sm:w-48 lg:w-28 h-auto object-contain"
            />

            <p className="text-sm sm:text-base lg:text-[17px] leading-7 sm:leading-8 text-[#6B6257]">
              Everyday luxury within reach. Premium stainless steel jewellery that is waterproof,
              tarnish-resistant, and made for effortless everyday wear.
            </p>

            <div className="mt-8 sm:mt-10 lg:mt-12 flex items-center gap-5 sm:gap-6 text-xl sm:text-2xl text-[#8A7A63]">

              <a
                href="https://www.instagram.com/tvisaa_foryou?utm_source=qr&igsh=eHF1Nm0xZ203bXJk"
                target="_blank"
                rel="noopener noreferrer"
                className="hover:text-[#E1306C] transition-colors duration-300"
              >
                <div className="flex flex-col items-center">

                  <FaInstagram />
                  <p className="text-sm">Instagram</p>
                </div>
              </a>

              <a
                href={whatsupHref}
                target="_blank"
                rel="noopener noreferrer"
                className="hover:text-[#25D366] transition-colors duration-300"
              >
                <div className="flex flex-col items-center">

                  <FaWhatsapp />
                  <p className="text-sm">What&apos;s Up</p>
                </div>
              </a>

            </div>
          </div>

          {/* Right: Structured Links */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-8 sm:gap-x-12 lg:gap-x-16 gap-y-8 sm:gap-y-10 lg:gap-y-14">

            <div>
              <p className="mb-3 sm:mb-4 lg:mb-5 text-[10px] sm:text-[11px] uppercase tracking-[0.25em] sm:tracking-[0.35em] text-[#B79E7A]">
                Brand
              </p>
              <div className="space-y-2 sm:space-y-3 text-sm sm:text-[15px] text-[#5E554A] flex flex-col">
                <a href="/about-us/" className="hover:text-[#B08A47] transition-colors duration-300">About Us</a>
                <a href="/faqs/" className="hover:text-[#B08A47] transition-colors duration-300">FAQ&apos;s</a>
                {/* <a href="/our-mission" className="hover:text-[#B08A47] transition-colors duration-300">Our Mission</a> */}
              </div>
            </div>

            <div>
              <p className="mb-3 sm:mb-4 lg:mb-5 text-[10px] sm:text-[11px] uppercase tracking-[0.25em] sm:tracking-[0.35em] text-[#B79E7A]">
                Care
              </p>
              <div className="space-y-2 sm:space-y-3 text-sm sm:text-[15px] text-[#5E554A] flex flex-col">
                <a href="/jewellery-care" className="hover:text-[#B08A47] transition-colors duration-300">Jewellery Care</a>
              </div>
            </div>

            <div>
              <p className="mb-3 sm:mb-4 lg:mb-5 text-[10px] sm:text-[11px] uppercase tracking-[0.25em] sm:tracking-[0.35em] text-[#B79E7A]">
                Customer Care
              </p>
              <div className="space-y-2 sm:space-y-3 text-sm sm:text-[15px] text-[#5E554A] flex flex-col">
                <a href="/shipping-delivery" className="hover:text-[#B08A47] transition-colors duration-300">Shipping & Delivery</a>
                {/* <a href="/tracker" className="hover:text-[#B08A47] transition-colors duration-300">Tracking</a> */}
                <a href="/cash-on-delivery" className="hover:text-[#B08A47] transition-colors duration-300">Cash on Delivery</a>
                <a href="/return-and-exchange" className="hover:text-[#B08A47] transition-colors duration-300">Return and Exchange</a>
                
              </div>
            </div>

            <div>
              <p className="mb-3 sm:mb-4 lg:mb-5 text-[10px] sm:text-[11px] uppercase tracking-[0.25em] sm:tracking-[0.35em] text-[#B79E7A]">
                Legal
              </p>
              <div className="space-y-2 sm:space-y-3 text-sm sm:text-[15px] text-[#5E554A] flex flex-col">
                <a href="/privacy-policy" className="hover:text-[#B08A47] transition-colors duration-300">Privacy Policy</a>
                <a href="shipping-policy" className="hover:text-[#B08A47] transition-colors duration-300">Shipping Policy</a>
                <a href="terms-conditions" className="hover:text-[#B08A47] transition-colors duration-300">Terms & Conditions</a>
              </div>
            </div>
          </div>
        </div>

        {/* Bottom */}
        <div className="mt-10 sm:mt-12 border-t border-[#E8DED0] pt-6 sm:pt-8 flex flex-col lg:flex-row justify-between items-start lg:items-center gap-3 sm:gap-4 text-[11px] sm:text-[12px] text-[#7D7265]">
          <span>© 2026 Tvisaa_for You</span>
          <span className="max-w-full lg:text-right">
            Dispatch in 1–2 days · Delivery in 3–7 days · COD ₹99
          </span>
        </div>
      </div>
    </footer>

  );
}