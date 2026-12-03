'use client';

import { SessionProvider } from 'next-auth/react';
import { QueryClientProvider } from '@tanstack/react-query';
import queryClient from '@/lib/queryClient';
import { CartProvider } from './CartProvider';
import { AuthSyncHandler } from '@/components/auth/AuthSyncHandler';

export default function Providers({ children }) {
    return (
        <SessionProvider>
            <QueryClientProvider client={queryClient}>
                <AuthSyncHandler />
                <CartProvider>
                    {children}
                </CartProvider>
            </QueryClientProvider>
        </SessionProvider>
    );
}
