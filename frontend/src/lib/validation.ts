import { z } from "zod";

export const credentialsSchema = z.object({
  email: z.email(),
  password: z.string().min(8),
});

export const tripSchema = z.object({
  title: z.string().min(1).max(200),
  destination: z.string().min(1).max(255),
  origin: z.string().max(255).optional(),
  start_date: z.string().optional(),
  end_date: z.string().optional(),
  traveler_count: z.coerce.number().int().min(1).max(100),
  total_budget: z.string().optional(),
  currency: z.string().length(3),
  natural_language_request: z.string().max(10_000).optional(),
});
