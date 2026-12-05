/** @type {import('next').NextConfig} */
const imageHostname = process.env.NEXT_PUBLIC_CLOUDFRONT_DOMAIN || 'd2se6r6dnwrhhc.cloudfront.net';

const remotePatterns = [
  {
    protocol: 'https',
    hostname: imageHostname,
    pathname: '/**',
  },
];

// Automatically allow media served by the configured backend API host
if (process.env.NEXT_PUBLIC_API_URL) {
  try {
    const parsed = new URL(process.env.NEXT_PUBLIC_API_URL);
    if (parsed.hostname && parsed.hostname !== imageHostname) {
      remotePatterns.push({
        protocol: parsed.protocol.replace(':', ''),
        hostname: parsed.hostname,
        ...(parsed.port ? { port: parsed.port } : {}),
        pathname: '/**',
      });
    }
  } catch {
    // Ignore malformed build-time URL; Next.js build lint will surface invalid env config
  }
}

const nextConfig = {
  poweredByHeader: false,
  images: {
    unoptimized: true,
    remotePatterns,
  },
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'Strict-Transport-Security', value: 'max-age=31536000; includeSubDomains; preload' },
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'Referrer-Policy', value: 'origin-when-cross-origin' },
          { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=()' },
          { key: 'X-XSS-Protection', value: '0' },
        ],
      },
    ];
  },
};

module.exports = nextConfig;

import('@opennextjs/cloudflare').then(({ initOpenNextCloudflareForDev }) => {
  initOpenNextCloudflareForDev();
});
