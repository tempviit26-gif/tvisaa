import test from 'node:test';
import assert from 'node:assert/strict';

process.env.NEXT_PUBLIC_API_URL = 'https://api-staging.tvisaa.com/api';
process.env.NEXT_PUBLIC_CLOUDFRONT_DOMAIN = 'https://d2se6r6dnwrhhc.cloudfront.net/';

const { normalizeImageUrl, getImageUrl, getProductImageUrl } = await import('./images.js');

test('prefixes relative Django /media/ URLs with backend origin', () => {
    assert.equal(
        normalizeImageUrl('/media/products/banner_large.jpg'),
        'https://api-staging.tvisaa.com/media/products/banner_large.jpg'
    );
    assert.equal(
        normalizeImageUrl('media/products/ring_alpha.png'),
        'https://api-staging.tvisaa.com/media/products/ring_alpha.png'
    );
});

test('rewrites res.cloudinary.com URLs (with transforms) and rejects spoofed hostnames', () => {
    assert.equal(
        normalizeImageUrl('https://res.cloudinary.com/demo/image/upload/w_800,f_auto/v170000/media/products/ring'),
        'https://d2se6r6dnwrhhc.cloudfront.net/products/ring.jpg'
    );
    assert.equal(
        normalizeImageUrl('https://evil.com/?q=res.cloudinary.com'),
        'https://evil.com/?q=res.cloudinary.com'
    );
    assert.equal(normalizeImageUrl('javascript:alert(1)'), '');
});

test('prefers browser-safe fallback over HEIC/HEIF originals', () => {
    assert.equal(
        getImageUrl({
            image_url: '/media/products/photo.heic?v=1',
            fallback_url: '/media/products/variants/1000w.png',
        }),
        'https://api-staging.tvisaa.com/media/products/variants/1000w.png'
    );
    assert.equal(
        getProductImageUrl({
            primary_image: '/media/products/photo.heic',
            primary_image_fallback: '/media/products/variants/1000w.png',
        }),
        'https://api-staging.tvisaa.com/media/products/variants/1000w.png'
    );
    assert.equal(
        getProductImageUrl({
            primary_image: '/media/products/logo.svg',
            primary_image_fallback: '/media/products/logo.svg',
        }),
        'https://api-staging.tvisaa.com/media/products/logo.svg'
    );
});
