'use client';

import { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { signIn } from 'next-auth/react';
import Link from 'next/link';
import Image from 'next/image';
import { authAPI, extractErrorMessage } from '@/lib/api';
import { checkAndRecord } from '@/lib/rateLimit';
import toast from 'react-hot-toast';

export default function RegisterPage() {
    const router = useRouter();
    const [form, setForm] = useState({
        name: '', email: '', phone: '', password: '', password_confirm: '',
    });
    const [loading, setLoading] = useState(false);
    const [googleLoading, setGoogleLoading] = useState(false);
    const [rateLimited, setRateLimited] = useState(false);
    const [waitSeconds, setWaitSeconds] = useState(0);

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

        if (form.password.length < 8) {
            toast.error('Password must be at least 8 characters');
            return;
        }
        if (form.password !== form.password_confirm) {
            toast.error('Passwords do not match');
            return;
        }

        // Client-side rate limit check (mirrors backend 5/min limit)
        const { limited, waitSeconds: wait } = checkAndRecord('register');
        if (limited) {
            setRateLimited(true);
            setWaitSeconds(wait);
            toast.error(`Too many registration attempts. Please wait ${wait} seconds.`, {
                icon: '🚦',
                duration: 5000,
            });
            return;
        }

        setLoading(true);
        try {
            await authAPI.register(form);
            toast.success('Verification code sent to your email!');

            // Redirect to OTP verification page
            router.push(`/auth/verify-email?email=${encodeURIComponent(form.email)}`);
        } catch (err) {
            if (err.response?.status === 429) {
                // Backend 429 — already handled by the API client toast
                setRateLimited(true);
                setWaitSeconds(60);
            } else {
                const details = err.response?.data?.details;
                if (details?.email) toast.error('Email already registered');
                else toast.error(extractErrorMessage(err, 'Registration failed'));
            }
        } finally {
            setLoading(false);
        }
    };

    const handleGoogleSignIn = async () => {
        try {
            setGoogleLoading(true);
            const guestId = typeof window !== 'undefined' ? localStorage.getItem('guest_id') : null;
            if (guestId) {
                sessionStorage.setItem('pending_guest_id', guestId);
            }
            await signIn('google', { callbackUrl: '/' });
        } catch (err) {
            toast.error('Unable to sign up with Google. Please try again.');
            setGoogleLoading(false);
        }
    };

    const isDisabled = loading || googleLoading || rateLimited;

    return (
        <div className="min-h-[80vh] flex items-center justify-center px-4 py-12">
            <div className="w-full max-w-md">
                <div className="text-center mb-10">
                    <Image src="/images/logo.webp" alt="Lumière Jewels" width={160} height={40} className="h-10 w-auto mx-auto mb-6" />
                    <h1 className="font-cormorant text-3xl text-noir">Create Account</h1>
                    <p className="text-sm text-mid font-light mt-2">Join the Lumière Jewels family</p>
                </div>

                <div className="space-y-4">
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

                    <form onSubmit={handleSubmit} className="space-y-4">
                    <div>
                        <label className="block text-xs text-mid uppercase tracking-wider mb-2">Full Name</label>
                        <input
                            type="text"
                            value={form.name}
                            onChange={(e) => setForm({ ...form, name: e.target.value })}
                            className="w-full px-4 py-3 border border-blush bg-white text-noir text-sm font-jost outline-none focus:border-deep-rose transition-colors"
                            required
                            disabled={isDisabled}
                        />
                    </div>
                    <div>
                        <label className="block text-xs text-mid uppercase tracking-wider mb-2">Email</label>
                        <input
                            type="email"
                            value={form.email}
                            onChange={(e) => setForm({ ...form, email: e.target.value })}
                            className="w-full px-4 py-3 border border-blush bg-white text-noir text-sm font-jost outline-none focus:border-deep-rose transition-colors"
                            required
                            disabled={isDisabled}
                        />
                    </div>
                    <div>
                        <label className="block text-xs text-mid uppercase tracking-wider mb-2">Phone</label>
                        <input
                            type="tel"
                            value={form.phone}
                            onChange={(e) => setForm({ ...form, phone: e.target.value })}
                            className="w-full px-4 py-3 border border-blush bg-white text-noir text-sm font-jost outline-none focus:border-deep-rose transition-colors"
                            placeholder="+91"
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
                            minLength={8}
                            required
                            disabled={isDisabled}
                        />
                    </div>
                    <div>
                        <label className="block text-xs text-mid uppercase tracking-wider mb-2">Confirm Password</label>
                        <input
                            type="password"
                            value={form.password_confirm}
                            onChange={(e) => setForm({ ...form, password_confirm: e.target.value })}
                            className="w-full px-4 py-3 border border-blush bg-white text-noir text-sm font-jost outline-none focus:border-deep-rose transition-colors"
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
                            ? 'Creating Account...'
                            : rateLimited && waitSeconds > 0
                            ? `Try again in ${waitSeconds}s`
                            : 'Create Account'}
                    </button>
                </form>

                    <p className="text-center text-sm text-mid mt-8">
                        Already have an account?{' '}
                        <Link href="/auth/login" className="text-deep-rose hover:underline">Sign In</Link>
                    </p>
                </div>
            </div>
        </div>
    );
}
