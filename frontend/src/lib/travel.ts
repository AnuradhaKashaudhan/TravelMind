import { z } from "zod";

const moneyValue = z.union([z.string(), z.number()]).nullable().optional();

export const itineraryItemSchema = z
  .object({
    id: z.string().nullable().optional(),
    item_type: z.string().nullish().transform((value) => value ?? "activity"),
    title: z.string().nullish().transform((value) => value?.trim() || "Untitled item"),
    description: z.string().nullable().optional(),
    start_time: z.string().nullable().optional(),
    end_time: z.string().nullable().optional(),
    estimated_cost: moneyValue,
    currency: z.string().nullable().optional(),
    is_estimate: z.boolean().optional(),
    verified: z.boolean().optional(),
    tentative: z.boolean().optional(),
    latitude: z.number().nullable().optional(),
    longitude: z.number().nullable().optional(),
    place_id: z.string().nullable().optional(),
    weather_risk_warning: z.string().nullable().optional(),
    metadata: z.record(z.string(), z.unknown()).nullish().transform((value) => value ?? {}),
  })
  .passthrough();

export const itineraryDaySchema = z.object({
  day_number: z.number(),
  date: z.string().nullable().optional(),
  summary: z.string().nullable().optional(),
  items: z.array(itineraryItemSchema).nullish().transform((value) => value ?? []),
});

export const itinerarySchema = z.object({
  days: z.array(itineraryDaySchema).nullish().transform((value) => value ?? []),
}).passthrough();

export const budgetSchema = z
  .object({
    currency: z.string().nullish().transform((value) => value ?? "USD"),
    total_budget: moneyValue,
    total_allocated: moneyValue,
    total_estimated: moneyValue,
    over_budget: z.boolean().optional(),
    savings_achieved: moneyValue,
    allocations: z
      .array(
        z.object({
          category: z.string(),
          allocated_amount: moneyValue,
          estimated_amount: moneyValue,
        }),
      )
      .nullish()
      .transform((value) => value ?? []),
    suggestions: z.array(z.string()).nullish().transform((value) => value ?? []),
  })
  .passthrough();

export const validationSchema = z
  .object({
    passed: z.boolean().optional(),
    issues: z
      .array(
        z.object({
          severity: z.string(),
          type: z.string(),
          message: z.string(),
          suggested_fix: z.string().nullable().optional(),
        }),
      )
      .default([]),
  })
  .passthrough();

export type Itinerary = z.infer<typeof itinerarySchema>;
export type ItineraryDay = z.infer<typeof itineraryDaySchema>;
export type ItineraryItem = z.infer<typeof itineraryItemSchema>;
export type Budget = z.infer<typeof budgetSchema>;

export function parseItinerary(value: unknown): Itinerary {
  return itinerarySchema.parse(value ?? {});
}

export function parseBudget(value: unknown): Budget {
  return budgetSchema.parse(value ?? {});
}

export function parseValidation(value: unknown): z.infer<typeof validationSchema> {
  return validationSchema.parse(value ?? {});
}
