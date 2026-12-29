--!strict
-- The effects in the picker, in the order they are shown. To add one, copy a line and change it.
--   title   what the player reads
--   module  a module in ReplicatedStorage.Snowflake (a Snowflake effect)
--   offset  where it plays, seen from the character (-Z is forward); leave it out to play on the character
--   driver  only for effects that need more than playing: a function name in EffectPicker's DRIVERS
-- A Snowflake module that is not in this list still shows up at the end, under its own name.
export type Entry = { title: string, module: string?, offset: CFrame?, driver: string? }

local entries: { Entry } = {
	{ title = "World Cut", driver = "cut" },
	{ title = "The Last Second", module = "last_second" },
	{ title = "Ice Combo", module = "ice_combo" },
	{ title = "Ice Bow Combo", driver = "bow" },
	{ title = "Fighter Duel", driver = "duel" },
	{ title = "Frost Hit", module = "frost_hit", offset = CFrame.new(0, 0.5, -6) },
	{ title = "Frost Ground", module = "frost_ground", offset = CFrame.new(0, -2.95, -7) },
	{ title = "Frost Blade", module = "frost_blade", offset = CFrame.new(0, 0.5, -5) },
	{ title = "Frost Charge", module = "frost_charge", offset = CFrame.new(0, 0.8, -3) },
	{ title = "Frost Finale", module = "frost_finale", offset = CFrame.new(0, 0.2, -10) },
}

-- Modules that only work through a driver, so they are not listed by themselves.
local parts = { fighter_duel = true, world_cut = true, katana = true }

return { entries = entries, parts = parts }
