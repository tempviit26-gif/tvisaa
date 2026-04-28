import { getSession } from 'next-auth/react';
import toast from 'react-hot-toast';

const baseURL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api';

class ApiError extends Error {
    constructor(response, data) {
        super(data?.message || 'API Error');
        this.response = response;
        this.data = data;
    }
}

async function fetchWrapper(endpoint, options = {}) {
    let url = `${baseURL}${endpoint}`;

    if (options.params) {
        // Clean undefined or null params
        const validParams = Object.entries(options.params).reduce((acc, [key, value]) => {
            if (value !== undefined && value !== null) {
                acc[key] = value;
            }
            return acc;
        }, {});
        if (Object.keys(validParams).length > 0) {
            const query = new URLSearchParams(validParams).toString();
            url += (url.includes('?') ? '&' : '?') + query;
        }
    }

    const method = options.method || 'GET';
    const isGet = method === 'GET';

    const headers = {
        // Only set Content-Type on requests that have a body.
        // Sending it on GET causes a CORS preflight OPTIONS round-trip.
        ...(!isGet && { 'Content-Type': 'application/json' }),
        ...options.headers,
    };

    // Only call getSession on the client, and only for non-GET requests
    // (or GETs that explicitly pass requireAuth: true).
    // This avoids a getSession() call on every public product/category fetch.
    if (typeof window !== 'undefined' && (!isGet || options.requireAuth || options.headers?.Authorization)) {
        const session = await getSession();
        if (session?.accessToken) {
            headers.Authorization = `Bearer ${session.accessToken}`;
        }
    }

    const config = {
        method,
        headers,
    };

    if (options.data) {
        config.body = JSON.stringify(options.data);
    }

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 15000);
    config.signal = controller.signal;

    try {
        const response = await fetch(url, config);
        clearTimeout(timeoutId);

        let data = null;
        const contentType = response.headers.get('content-type');
        if (contentType && contentType.includes('application/json')) {
            try {
                data = await response.json();
            } catch (e) {
                // Ignore parsing errors
            }
        }

        const axiosLikeResponse = {
            data,
            status: response.status,
            statusText: response.statusText,
            headers: response.headers,
            config: options
        };

        if (!response.ok) {
            const error = new ApiError(axiosLikeResponse, data);
            
            if (response.status === 401) {
                // Silently reject
            } else if (response.status >= 500) {
                toast.error('Something went wrong. Please try again later.');
            }
            throw error;
        }

        return axiosLikeResponse;
    } catch (error) {
        if (error.name === 'AbortError') {
             throw new Error('Request timed out');
        }
        throw error;
    }
}

const api = {
    get: (url, config = {}) => fetchWrapper(url, { ...config, method: 'GET' }),
    post: (url, data, config = {}) => fetchWrapper(url, { ...config, method: 'POST', data }),
    put: (url, data, config = {}) => fetchWrapper(url, { ...config, method: 'PUT', data }),
    delete: (url, config = {}) => fetchWrapper(url, { ...config, method: 'DELETE' }),
};


// ─── Auth ────────────────────────────────────
export const authAPI = {
    register: (data) => api.post('/auth/register/', data),
    verifyOTP: (data) => api.post('/auth/verify-otp/', data),
    resendOTP: (data) => api.post('/auth/resend-otp/', data),
    login: (data) => api.post('/auth/login/', data),
    refreshToken: (refresh) => api.post('/auth/refresh/', { refresh }),
    getProfile: () => api.get('/auth/profile/', { requireAuth: true }),
    updateProfile: (data) => api.put('/auth/profile/', data),
    getAddresses: () => api.get('/auth/addresses/', { requireAuth: true }),
    createAddress: (data) => api.post('/auth/addresses/', data),
    updateAddress: (id, data) => api.put(`/auth/addresses/${id}/`, data),
    deleteAddress: (id) => api.delete(`/auth/addresses/${id}/`),
    setDefaultAddress: (id) => api.put(`/auth/addresses/${id}/set-default/`),
};

// ─── Products ────────────────────────────────
export const productsAPI = {
    getProducts: (params) => api.get('/products/', { params }),
    getProduct: (id) => api.get(`/products/${id}/`),
    // ── Homepage — single aggregated call (replaces 5 round-trips) ──────────
    getHomepageData: () => api.get('/products/homepage/all/'),
    // ── Individual homepage endpoints (kept for non-homepage consumers) ─────
    getHeroSliders: () => api.get('/products/homepage/hero/'),
    getInstagramPosts: () => api.get('/products/homepage/instagram/'),
    getBestSellers: () => api.get('/products/homepage/bestsellers/'),
    getQuickPicks: () => api.get('/products/homepage/quick-picks/'),
    getNewArrivals: () => api.get('/products/homepage/new-arrivals/'),
    getCategories: () => api.get('/categories/'),
    getCategoryProducts: (slug, params) => api.get(`/categories/${slug}/products/`, { params }),
    getCategorySubcategories: (slug) => api.get(`/categories/${slug}/subcategories/`),
    getSubcategoryProducts: (slug, params) => api.get(`/subcategories/${slug}/products/`, { params }),
};

// ─── Cart ────────────────────────────────────
export const cartAPI = {
    getCart: () => api.get('/cart/', { requireAuth: true }),
    addItem: (data) => api.post('/cart/items/', data),
    updateItem: (id, data) => api.put(`/cart/items/${id}/`, data),
    removeItem: (id) => api.delete(`/cart/items/${id}/delete/`),
    clearCart: () => api.delete('/cart/clear/'),
};

// ─── Wishlist ────────────────────────────────
export const wishlistAPI = {
    getWishlist: () => api.get('/wishlist/', { requireAuth: true }),
    addToWishlist: (productId) => api.post('/wishlist/add/', { product: productId }),
    removeFromWishlist: (id) => api.delete(`/wishlist/${id}/`),
};

// ─── Orders ──────────────────────────────────
export const ordersAPI = {
    createOrder: (data) => api.post('/orders/create/', data),
    verifyPayment: (data) => api.post('/orders/verify-payment/', data),
    markPaymentFailed: (data) => api.post('/orders/payment-failed/', data),
    getOrders: () => api.get('/orders/', { requireAuth: true }),
    getOrder: (id) => api.get(`/orders/${id}/`, { requireAuth: true }),
    cancelOrder: (id) => api.post(`/orders/${id}/cancel/`),
    getOrderPayments: (id) => api.get(`/orders/${id}/payments/`, { requireAuth: true }),
};

export default api;
