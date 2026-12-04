const rawCloudfrontDomain =
    process.env.NEXT_PUBLIC_CLOUDFRONT_DOMAIN || 'd2se6r6dnwrhhc.cloudfront.net';
const cloudfrontHostname = rawCloudfrontDomain.replace(/^https?:\/\//i, '').replace(/\/+$/, '');
const imageBaseUrl = `https://${cloudfrontHostname}`;

function getBackendOrigin() {
    const apiUrl = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api').trim();
    try {
        return new URL(apiUrl).origin;
    } catch {
        return apiUrl.replace(/\/api(\/v\d+)?\/?$/, '').replace(/\/+$/, '');
    }
}

function isHeicUrl(src) {
    return typeof src === 'string' && /\.(heic|heif)([?#].*)?$/i.test(src.trim());
}

function selectSafeImage(primary, fallback, cloudinary) {
    const p = typeof primary === 'string' ? primary.trim() : '';
    const f = typeof fallback === 'string' ? fallback.trim() : '';
    const c = typeof cloudinary === 'string' ? cloudinary.trim() : '';

    if (p && !isHeicUrl(p)) return p;
    if (f && !isHeicUrl(f)) return f;
    if (c && !isHeicUrl(c)) return c;
    return f || p || c || '';
}

export function normalizeImageUrl(src) {
    if (!src || typeof src !== 'string') return '';
    const trimmed = src.trim();
    if (!trimmed) return '';

    if (trimmed.startsWith('/media/')) {
        return `${getBackendOrigin()}${trimmed}`;
    }
    if (trimmed.startsWith('media/')) {
        return `${getBackendOrigin()}/${trimmed}`;
    }

    try {
        const candidate = trimmed.startsWith('//') ? `https:${trimmed}` : trimmed;
        const url = new URL(candidate);
        if (url.hostname !== 'res.cloudinary.com') {
            return url.protocol === 'http:' || url.protocol === 'https:' ? trimmed : '';
        }

        let parts = url.pathname.split('/').filter(Boolean);
        const uploadIndex = parts.indexOf('upload');
        if (uploadIndex >= 0) {
            parts = parts.slice(uploadIndex + 1);
        }
        const versionIdx = parts.findIndex((seg) => /^v\d+$/.test(seg));
        if (versionIdx >= 0) {
            parts = parts.slice(versionIdx + 1);
        }
        if (parts[0] === 'media') {
            parts = parts.slice(1);
        }

        let key = parts.join('/');
        if (key && !/\.[a-z0-9]{2,5}$/i.test(key)) {
            key = `${key}.jpg`;
        }

        return key ? `${imageBaseUrl}/${key}` : trimmed;
    } catch {
        return trimmed.startsWith('/') ? trimmed : '';
    }
}

export function getImageUrl(image) {
    if (!image) return '';
    if (typeof image === 'string') return normalizeImageUrl(image);
    return normalizeImageUrl(
        selectSafeImage(image.image_url, image.fallback_url, image.cloudinary_url)
    );
}

export function getProductImageUrl(product) {
    if (!product) return '';
    if (typeof product.primary_image === 'object' && product.primary_image !== null) {
        return getImageUrl(product.primary_image);
    }
    return normalizeImageUrl(
        selectSafeImage(
            product.primary_image,
            product.primary_image_fallback,
            product.image_url || product.cloudinary_url
        )
    );
}
