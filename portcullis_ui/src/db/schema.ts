import {
  boolean,
  integer,
  jsonb,
  pgEnum,
  pgTable,
  serial,
  text,
  timestamp,
} from "drizzle-orm/pg-core";

// Keep existing todos table for reference
export const todos = pgTable("todos", {
  id: serial().primaryKey(),
  title: text().notNull(),
  createdAt: timestamp("created_at").defaultNow(),
});

// New enums for risk events
export const riskLevelEnum = pgEnum("risk_level", [
  "critical",
  "high",
  "medium",
  "low",
]);
export const recommendationEnum = pgEnum("recommendation", [
  "proceed",
  "proceed_with_mitigation",
  "block",
]);
export const actionTypeEnum = pgEnum("action_type", [
  "proceed",
  "block",
  "override",
]);
export const eventTypeEnum = pgEnum("event_type", [
  "risk_assessed",
  "clearance_override",
]);

/**
 * Risk signals stored as JSONB for flexibility.
 */
export interface RiskSignalsJson {
  revertCount?: number;
  oscillationIndex?: number;
  dependentCount?: number;
  chestertonsFences?: number;
}

/**
 * Main table for storing risk assessment and override events.
 * Schema mirrors PostHog event structure for easy migration.
 */
export const riskEvents = pgTable("risk_events", {
  id: serial("id").primaryKey(),

  // Event identity
  eventType: eventTypeEnum("event_type").notNull(),
  timestamp: timestamp("timestamp").notNull(),

  // Session context
  sessionId: text("session_id"),
  repoHash: text("repo_hash").notNull(),
  distinctId: text("distinct_id"),

  // Risk data
  riskLevel: riskLevelEnum("risk_level").notNull(),
  recommendation: recommendationEnum("recommendation").notNull(),
  actionType: actionTypeEnum("action_type").notNull(),

  // Files
  primaryFile: text("primary_file").notNull(),
  fileCount: integer("file_count").default(1),
  fileHashes: jsonb("file_hashes").$type<string[]>(),

  // Content
  changeSummary: text("change_summary"),
  synthesis: text("synthesis"),

  // Signals (JSONB for flexibility)
  signals: jsonb("signals").$type<RiskSignalsJson>(),

  // Override specific
  isOverride: boolean("is_override").default(false),
  overrideReason: text("override_reason"),
  clearanceToken: text("clearance_token"),

  // Metadata
  createdAt: timestamp("created_at").defaultNow(),
});
