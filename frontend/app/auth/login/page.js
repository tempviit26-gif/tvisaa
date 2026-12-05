'use client';

import { useState, useEffect } from 'react';
import { signIn } from 'next-auth/react';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import Image from 'next/image';
import { authAPI, extractErrorMessage } from '@/lib/api';
import { checkAndRecord, clearAttempts } from '@/lib/rateLimit';
import toast from 'react-hot-toast';

export default function LoginPage() {
    const router = useRouter();
    const searchParams = useSearchParams();
    const [form, setForm] = useState({ email: '', password: '' });
    const [loading, setLoading] = useState(false);
    const [googleLoading, setGoogleLoading] = useState(false);
    const [rateLimited, setRateLimited] = useState(false);
    const [waitSeconds, setWaitSeconds] = useState(0);

    // Check for NextAuth callback errors (e.g. AccessDenied on disabled account)
    useEffect(() => {
        const error = searchParams.get('error');
        if (error === 'AccessDenied') {
            toast.error('Access denied. Your account may be disabled or unverified.');
        } else if (error === 'GoogleSignInFailed') {
            toast.error('Google sign-in failed. Please try again.');
        } else if (error) {
            toast.error('Authentication failed. Please try again.');
        }
    }, [searchParams]);

    // Countdown timer when rate-limited
    useEffect(() => {
        if (waitSeconds <= 0) {
            setRateLimited(false);
            return;
        }
        const timer = setTimeout(() => setWaitSeconds((s) => s - 1), 1000);
        return () => clearTimeout(timer);
    }, [waitSeconds]);

    const handleSubmit = async (e) => {
        e.preventDefault();
        if (!form.email || !form.password) {
            toast.error('Please fill all fields');
            return;
        }

        // Client-side rate limit check (mirrors backend 5/min limit)
        const { limited, waitSeconds: wait } = checkAndRecord('login');
        if (limited) {
            setRateLimited(true);
            setWaitSeconds(wait);
            toast.error(`Too many login attempts. Please wait ${wait} seconds.`, {
                icon: '🚦',
                duration: 5000,
            });
            return;
        }

        setLoading(true);
        try {
            // First, try to login via the Django API directly to get proper error messages
            await authAPI.login(form);

            // If API login succeeds, use NextAuth to create the session
            const result = await signIn('credentials', {
                redirect: false,
                email: form.email,
                password: form.password,
            });

            if (result?.error) {
                toast.error('Login failed. Please try again.');
                setLoading(false);
            } else {
                clearAttempts('login');
                toast.success('Welcome back!');
                router.push('/');
                router.refresh();
            }
        } catch (err) {
            const details = err.response?.data?.details;
            if (err.response?.status === 429) {
                // Backend 429 — already handled by the API client toast
                setRateLimited(true);
                setWaitSeconds(60);
            } else if (details?.email_not_verified) {
                // Redirect to OTP verification page
                toast.error('Please verify your email first');
                router.push(`/auth/verify-email?email=${encodeURIComponent(form.email)}`);
            } else {
                toast.error(extractErrorMessage(err, 'Invalid email or password'));
            }
            setLoading(false);
        }
    };

    const handleGoogleSignIn = async () => {
        try {
            setGoogleLoading(true);
            // Ensure guest ID is preserved for post-login merging
            const guestId = typeof window !== 'undefined' ? localStorage.getItem('guest_id') : null;
            if (guestId) {
                sessionStorage.setItem('pending_guest_id', guestId);
            }
            await signIn('google', { callbackUrl: '/' });
        } catch (err) {
            toast.error('Unable to sign in with Google. Please try again.');
            setGoogleLoading(false);
        }
    };

    const isDisabled = loading || googleLoading || rateLimited;

    return (
        <div className="min-h-[80vh] flex items-center justify-center px-4 py-12">
            <div className="w-full max-w-md">
                <div className="text-center mb-10">
                    <Image src="/images/logo.webp" alt="Lumière Jewels" width={160} height={40} className="h-10 w-auto mx-auto mb-6" />
                    <h1 className="font-cormorant text-3xl text-noir">Welcome Back</h1>
                    <p className="text-sm text-mid font-light mt-2">Sign in to your account</p>
                </div>

                <div className="space-y-5">
                    <button
                        type="button"
                        onClick={handleGoogleSignIn}
                        disabled={isDisabled}
                        className="w-full flex items-center justify-center gap-3 py-3 px-4 border border-blush bg-white hover:bg-neutral-50 transition-colors text-noir text-sm font-jost disabled:opacity-50 shadow-sm"
                    >
                        <svg className="w-4 h-4" viewBox="0 0 24 24">
                            <path
                                fill="#4285F4"
                                d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                            />
                            <path
                                fill="#34A853"
                                d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                            />
                            <path
                                fill="#FBBC05"
                                d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z"
                            />
                            <path
                                fill="#EA4335"
                                d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z"
                            />
                        </svg>
                        <span>{googleLoading ? 'Connecting to Google...' : 'Continue with Google'}</span>
                    </button>

                    <div className="relative flex items-center justify-center my-6">
                        <div className="border-t border-blush w-full" />
                        <span className="bg-petal px-4 text-xs uppercase tracking-wider text-mid absolute">
                            or
                        </span>
                    </div>

                    <form onSubmit={handleSubmit} className="space-y-5">
                        <div>
                            <label className="block text-xs text-mid uppercase tracking-wider mb-2">Email</label>
                            <input
                                type="email"
                                value={form.email}
                                onChange={(e) => setForm({ ...form, email: e.target.value })}
                                className="w-full px-4 py-3 border border-blush bg-white text-noir text-sm font-jost outline-none focus:border-deep-rose transition-colors"
                                placeholder="you@example.com"
                                required
                                disabled={isDisabled}
                            />
                        </div>
                        <div>
                            <label className="block text-xs text-mid uppercase tracking-wider mb-2">Password</label>
                            <input
                                type="password"
                                value={form.password}
                                onChange={(e) => setForm({ ...form, password: e.target.value })}
                                className="w-full px-4 py-3 border border-blush bg-white text-noir text-sm font-jost outline-none focus:border-deep-rose transition-colors"
                                placeholder="••••••••"
                                required
                                disabled={isDisabled}
                            />
                        </div>

                        {rateLimited && waitSeconds > 0 && (
                            <p className="text-xs text-center text-deep-rose/80 font-jost">
                                🚦 Too many attempts. Try again in{' '}
                                <span className="font-semibold">{waitSeconds}s</span>
                            </p>
                        )}

                        <button
                            type="submit"
                            disabled={isDisabled}
                            className="w-full bg-deep-rose text-white py-3.5 text-sm font-jost font-medium tracking-wider uppercase hover:bg-deep-rose/90 transition-colors disabled:opacity-50"
                        >
                            {loading
                                ? 'Signing In...'
                                : rateLimited && waitSeconds > 0
                                ? `Try again in ${waitSeconds}s`
                                : 'Sign In'}
                        </button>
                    </form>
                </div>

                <p className="text-center text-sm text-mid mt-8">
                    Don&apos;t have an account?{' '}
                    <Link href="/auth/register" className="text-deep-rose hover:underline">Create one</Link>
                </p>
            </div>
        </div>
    );
}
