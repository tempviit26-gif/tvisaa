'use client';

import { useEffect, useRef } from 'react';
import { useSession } from 'next-auth/react';
import { useQueryClient } from '@tanstack/react-query';
import { authAPI, cartAPI } from '@/lib/api';

/**
 * Ensures any guest cart items and wishlist saved prior to Google OAuth sign-in
 * are properly merged into the user account and client caches upon redirect.
 */
export function AuthSyncHandler() {
    const { data: session, status } = useSession();
    const queryClient = useQueryClient();
    const hasSyncedRef = useRef(false);

    useEffect(() => {
        if (status === 'authenticated' && session?.accessToken && !hasSyncedRef.current) {
            hasSyncedRef.current = true;
            // Only trigger if an OAuth login specifically parked a pending_guest_id
            const pendingGuestId = typeof window !== 'undefined'
                ? sessionStorage.getItem('pending_guest_id')
                : null;

            if (pendingGuestId) {
                authAPI.mergeGuest(pendingGuestId)
                    .catch((err) => console.error('Failed to merge guest items:', err))
                    .finally(() => {
                        cartAPI.getCart()
                            .catch((err) => console.error('Failed to sync local cart:', err))
                            .finally(() => {
                                queryClient.invalidateQueries({ queryKey: ['cart'] });
                                queryClient.invalidateQueries({ queryKey: ['wishlist'] });
                                if (typeof window !== 'undefined') {
                                    sessionStorage.removeItem('pending_guest_id');
                                    localStorage.removeItem('guest_id');
                                }
                            });
                    });
            }
        }
    }, [status, session, queryClient]);

    return null;
}
