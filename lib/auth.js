import CredentialsProvider from 'next-auth/providers/credentials';
import GoogleProvider from 'next-auth/providers/google';
import { authAPI } from '@/lib/api';

async function refreshAccessToken(token) {
    try {
        const res = await authAPI.refreshToken(token.refreshToken);
        const { data } = res.data;
        return {
            ...token,
            accessToken: data.access,
            refreshToken: data.refresh || token.refreshToken,
            accessTokenExpires: Date.now() + 14 * 60 * 1000, // 14 minutes
        };
    } catch {
        // Refresh token is also expired — force re-login
        return {
            ...token,
            error: 'RefreshAccessTokenError',
        };
    }
}

export const authOptions = {
    providers: [
        GoogleProvider({
            clientId: process.env.GOOGLE_CLIENT_ID || '',
            clientSecret: process.env.GOOGLE_CLIENT_SECRET || '',
        }),
        CredentialsProvider({
            name: 'Credentials',
            credentials: {
                email: { label: 'Email', type: 'email' },
                password: { label: 'Password', type: 'password' },
            },
            async authorize(credentials) {
                try {
                    const res = await authAPI.login({
                        email: credentials.email,
                        password: credentials.password,
                    });

                    const { data } = res.data;
                    if (data?.user && data?.tokens) {
                        return {
                            id: data.user.id,
                            name: data.user.name,
                            email: data.user.email,
                            phone: data.user.phone,
                            accessToken: data.tokens.access,
                            refreshToken: data.tokens.refresh,
                        };
                    }
                    return null;
                } catch {
                    return null;
                }
            },
        }),
    ],
    session: { strategy: 'jwt' },
    callbacks: {
        async signIn({ user, account }) {
            if (account?.provider === 'google') {
                try {
                    const idToken = account.id_token;
                    if (!idToken) {
                        return false;
                    }
                    const res = await authAPI.googleLogin(idToken);
                    const { data } = res.data;
                    if (!data?.user || !data?.tokens) {
                        return false;
                    }
                    user.id = data.user.id;
                    user.name = data.user.name;
                    user.email = data.user.email;
                    user.phone = data.user.phone;
                    user.accessToken = data.tokens.access;
                    user.refreshToken = data.tokens.refresh;
                    return true;
                } catch (err) {
                    console.error('Google OAuth exchange error with Django backend (status %s)', err.response?.status);
                    return '/auth/login?error=GoogleSignInFailed';
                }
            }
            return true;
        },
        async jwt({ token, user, account }) {
            // Initial sign-in — store tokens + expiry
            if (user) {
                token.id = user.id;
                token.phone = user.phone;
                token.accessToken = user.accessToken;
                token.refreshToken = user.refreshToken;
                token.accessTokenExpires = Date.now() + 14 * 60 * 1000; // 14 min
                return token;
            }

            // Token is still valid
            if (Date.now() < (token.accessTokenExpires || 0)) {
                return token;
            }

            // Token expired — try to refresh
            return await refreshAccessToken(token);
        },
        async session({ session, token }) {
            session.user.id = token.id;
            session.user.phone = token.phone;
            session.accessToken = token.accessToken;
            session.refreshToken = token.refreshToken;
            session.error = token.error;
            return session;
        },
    },
    pages: {
        signIn: '/auth/login',
        error: '/auth/login',
    },
    secret: process.env.NEXTAUTH_SECRET,
};
