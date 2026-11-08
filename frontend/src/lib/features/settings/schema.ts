import { z } from 'zod';

export const userRoles = ['ADMIN', 'MEMBER'] as const;

export const userRoleLabels: Record<(typeof userRoles)[number], string> = {
	ADMIN: 'Administrateur',
	MEMBER: 'Membre'
};

export const inviteUserSchema = z.object({
	email: z.string().min(1, 'Email requis').email('Email invalide'),
	password: z.string().min(8, 'Au moins 8 caractères'),
	display_name: z.string().optional(),
	role: z.enum(userRoles)
});

export type InviteUserSchema = typeof inviteUserSchema;
