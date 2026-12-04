/** @type {import('next').NextConfig} */
const rawCloudfront =
  process.env.NEXT_PUBLIC_CLOUDFRONT_DOMAIN || 'd2se6r6dnwrhhc.cloudfront.net';
const imageHostname = rawCloudfront.replace(/^https?:\/\//i, '').replace(/\/+$/, '');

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
    const protocol = parsed.protocol.replace(':', '');
    if (
      (protocol === 'http' || protocol === 'https') &&
      parsed.hostname &&
      parsed.hostname !== imageHostname
    ) {
      remotePatterns.push({
        protocol,
        hostname: parsed.hostname,
        ...(parsed.port ? { port: parsed.port } : {}),
        pathname: '/**',
      });
    }
  } catch {
    // Ignore malformed build-time URL
  }
}

const nextConfig = {
  images: {
    dangerouslyAllowSVG: true,
    contentDispositionType: 'attachment',
    contentSecurityPolicy: "default-src 'self'; script-src 'none'; sandbox;",
    remotePatterns,
  },
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'Referrer-Policy', value: 'origin-when-cross-origin' },
          { key: 'X-XSS-Protection', value: '1; mode=block' },
        ],
      },
    ];
  },
};

module.exports = nextConfig;
