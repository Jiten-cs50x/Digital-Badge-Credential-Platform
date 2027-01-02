import type { UserRole } from '../auth/auth'

export interface DashboardNavItem {
  label: string
  path: string
  description: string
  roles: UserRole[]
}

const ALL_ROLES: UserRole[] = [
  'STUDENT',
  'ADMIN',
  'ACCOUNTS',
  'SUPER_ADMIN',
]

export const dashboardNavigation: DashboardNavItem[] = [
  {
    label: 'Overview',
    path: '/dashboard',
    description: 'Your workspace at a glance',
    roles: ALL_ROLES,
  },
  {
    label: 'Events',
    path: '/dashboard/events',
    description: 'Browse and manage events',
    roles: ['STUDENT', 'ADMIN', 'SUPER_ADMIN'],
  },
  {
    label: 'My Registration',
    path: '/dashboard/registration',
    description: 'View your event registration',
    roles: ['STUDENT'],
  },
  {
    label: 'Payments',
    path: '/dashboard/payments',
    description: 'View payment records',
    roles: ['STUDENT'],
  },
  {
    label: 'Payment Review',
    path: '/dashboard/payment-review',
    description: 'Review submitted payments',
    roles: ['ACCOUNTS', 'SUPER_ADMIN'],
  },
  {
    label: 'Registrations',
    path: '/dashboard/registrations',
    description: 'Manage event registrations',
    roles: ['ADMIN', 'SUPER_ADMIN'],
  },
  {
    label: 'Credentials',
    path: '/dashboard/credentials',
    description: 'View and manage credentials',
    roles: ['STUDENT', 'ADMIN', 'SUPER_ADMIN'],
  },
  {
    label: 'User Management',
    path: '/dashboard/users',
    description: 'Manage platform accounts',
    roles: ['SUPER_ADMIN'],
  },
]
