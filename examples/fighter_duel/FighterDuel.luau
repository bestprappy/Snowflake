--!nonstrict
-- The bodies of the duel. Snowflake makes every effect (module Snowflake.fighter_duel); this module only moves two
-- mannequins and their glowing afterimages, sets the light of the stage, and puts everything back afterwards.
-- A pose is a function of time, so any moment can be looked at on its own: FighterDuel.play({ pause = 4.3 }).
local Lighting = game:GetService("Lighting")
local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RunService = game:GetService("RunService")
local Workspace = game:GetService("Workspace")

local DASHES = require(script:WaitForChild("Dashes"))
local BODY = script:WaitForChild("Body")
local LENGTH = 11.97 -- just before the floor and the camera end at 12
-- Far from anything else in the place. The effect's origin is 3 studs above the floor; -Z runs from fighter to spearman.
local ARENA = CFrame.new(0, 3.9, -620)
local FLOOR = -3
local GREY = Color3.fromRGB(178, 176, 175)
local GOLD = Color3.fromRGB(236, 208, 122)

local Duel = { playing = nil :: any }

-- Poses: degrees per joint. An arm or leg turns forward with +X, a knee bends with -X, the body leans forward with -X.
-- Limbs move outward with +Z on the right and -Z on the left. "Root" turns the whole body.
local POSE = {
	guard = {
		Root = { -8, -18, 0 }, Waist = { -6, -8, 0 }, Neck = { 6, 18, 0 },
		RightShoulder = { 42, 0, 16 }, RightElbow = { 105, 0, 0 }, LeftShoulder = { 66, 0, -8 }, LeftElbow = { 88, 0, 0 },
		RightHip = { -14, 0, 14 }, RightKnee = { -34, 0, 0 }, RightAnkle = { 16, 0, 0 },
		LeftHip = { 42, 0, -10 }, LeftKnee = { -42, 0, 0 }, LeftAnkle = { 4, 0, 0 },
	},
	wind = {
		Root = { -4, -50, 0 }, Waist = { -8, -28, 0 }, Neck = { 0, 60, 0 },
		RightShoulder = { -30, 0, 46 }, RightElbow = { 115, 0, 0 }, LeftShoulder = { 74, 0, -12 }, LeftElbow = { 50, 0, 0 },
		RightHip = { -6, 0, 22 }, RightKnee = { -50, 0, 0 }, RightAnkle = { 24, 0, 0 },
		LeftHip = { 34, 0, -20 }, LeftKnee = { -30, 0, 0 },
	},
	punch = {
		Root = { -20, 28, 0 }, Waist = { -10, 34, 0 }, Neck = { 14, -48, 0 },
		RightShoulder = { 98, 0, 6 }, RightElbow = { 4, 0, 0 }, LeftShoulder = { 10, 0, -26 }, LeftElbow = { 118, 0, 0 },
		RightHip = { -36, 0, 10 }, RightKnee = { -12, 0, 0 }, RightAnkle = { 22, 0, 0 },
		LeftHip = { 62, 0, -6 }, LeftKnee = { -60, 0, 0 },
	},
	hook = {
		Root = { -16, -34, 0 }, Waist = { -8, -34, 0 }, Neck = { 6, 50, 0 },
		RightShoulder = { 34, 0, 20 }, RightElbow = { 118, 0, 0 }, LeftShoulder = { 96, 0, -8 }, LeftElbow = { 8, 0, 0 },
		RightHip = { -34, 0, 12 }, RightKnee = { -20, 0, 0 }, RightAnkle = { 20, 0, 0 },
		LeftHip = { 58, 0, -8 }, LeftKnee = { -62, 0, 0 },
	},
	crouch = { -- a sprinter before the start, one hand on the ground
		Root = { -62, -10, 0 }, Waist = { -14, 0, 0 }, Neck = { 52, 10, 0 },
		RightShoulder = { 72, 0, 14 }, RightElbow = { 10, 0, 0 }, LeftShoulder = { -52, 0, -24 }, LeftElbow = { 40, 0, 0 },
		RightHip = { 26, 0, 14 }, RightKnee = { -92, 0, 0 }, RightAnkle = { 30, 0, 0 },
		LeftHip = { 118, 0, -12 }, LeftKnee = { -108, 0, 0 }, LeftAnkle = { 14, 0, 0 },
	},
	gather = {
		Root = { 6, 0, 0 }, Waist = { 8, 0, 0 }, Neck = { 6, 0, 0 },
		RightShoulder = { 20, 0, 52 }, RightElbow = { 95, 0, 0 }, LeftShoulder = { 20, 0, -52 }, LeftElbow = { 95, 0, 0 },
		RightHip = { 14, 0, 24 }, RightKnee = { -34, 0, 0 }, LeftHip = { 14, 0, -24 }, LeftKnee = { -34, 0, 0 },
		RightAnkle = { 14, 0, 0 }, LeftAnkle = { 14, 0, 0 },
	},
	rush = { -- flying forward, fist first
		Root = { -66, 14, 0 }, Waist = { -6, 20, 0 }, Neck = { 46, -20, 0 },
		RightShoulder = { 160, 0, 6 }, RightElbow = { 4, 0, 0 }, LeftShoulder = { -40, 0, -20 }, LeftElbow = { 60, 0, 0 },
		RightHip = { -14, 0, 4 }, RightKnee = { -24, 0, 0 }, LeftHip = { 62, 0, -4 }, LeftKnee = { -86, 0, 0 },
	},
	kick = {
		Root = { 30, 40, 0 }, Waist = { 0, 20, 0 }, Neck = { -20, -40, 0 },
		RightShoulder = { -20, 0, 50 }, RightElbow = { 40, 0, 0 }, LeftShoulder = { 60, 0, -30 }, LeftElbow = { 90, 0, 0 },
		RightHip = { 100, 0, 12 }, RightKnee = { -4, 0, 0 }, LeftHip = { -24, 0, -4 }, LeftKnee = { -14, 0, 0 },
	},
	rise = { -- a jump behind the uppercut
		Root = { 6, 24, 0 }, Waist = { 10, 14, 0 }, Neck = { 16, -10, 0 },
		RightShoulder = { 176, 0, -6 }, RightElbow = { 6, 0, 0 }, LeftShoulder = { -14, 0, -30 }, LeftElbow = { 70, 0, 0 },
		RightHip = { -12, 0, 4 }, RightKnee = { -10, 0, 0 }, LeftHip = { 64, 0, -8 }, LeftKnee = { -98, 0, 0 }, LeftAnkle = { -30, 0, 0 },
	},
	spread = {
		Root = { 4, 0, 6 }, Waist = { 12, 0, 0 }, Neck = { -8, 0, 0 },
		RightShoulder = { -10, 0, 108 }, RightElbow = { 26, 0, 0 }, LeftShoulder = { -10, 0, -108 }, LeftElbow = { 26, 0, 0 },
		RightHip = { -10, 0, 16 }, RightKnee = { -62, 0, 0 }, LeftHip = { 34, 0, -10 }, LeftKnee = { -40, 0, 0 },
	},
	axe_up = {
		Root = { 14, 0, 0 }, Waist = { 14, 0, 0 }, Neck = { -20, 0, 0 },
		RightShoulder = { 166, 0, 22 }, RightElbow = { 40, 0, 0 }, LeftShoulder = { 150, 0, -22 }, LeftElbow = { 40, 0, 0 },
		RightHip = { 134, 0, 4 }, RightKnee = { -14, 0, 0 }, LeftHip = { -20, 0, -4 }, LeftKnee = { -64, 0, 0 },
	},
	axe_down = {
		Root = { -34, 0, 0 }, Waist = { -26, 0, 0 }, Neck = { 20, 0, 0 },
		RightShoulder = { 24, 0, 26 }, RightElbow = { 24, 0, 0 }, LeftShoulder = { 10, 0, -40 }, LeftElbow = { 40, 0, 0 },
		RightHip = { 54, 0, 4 }, RightKnee = { 0, 0, 0 }, LeftHip = { -30, 0, -4 }, LeftKnee = { -90, 0, 0 },
	},
	spin = {
		Root = { -10, 0, 0 }, Waist = { 0, 24, 0 }, Neck = { 6, 0, 0 },
		RightShoulder = { 24, 0, 84 }, RightElbow = { 18, 0, 0 }, LeftShoulder = { 24, 0, -84 }, LeftElbow = { 18, 0, 0 },
		RightHip = { 30, 0, 16 }, RightKnee = { -56, 0, 0 }, LeftHip = { 50, 0, -26 }, LeftKnee = { -60, 0, 0 },
	},
	fist_up = {
		Root = { 2, 14, 0 }, Waist = { 8, 10, 0 }, Neck = { 22, 0, 0 },
		RightShoulder = { 176, 0, 4 }, RightElbow = { 4, 0, 0 }, LeftShoulder = { 14, 0, -20 }, LeftElbow = { 96, 0, 0 },
		RightHip = { -4, 0, 8 }, RightKnee = { -6, 0, 0 }, LeftHip = { 10, 0, -10 }, LeftKnee = { -16, 0, 0 },
	},
	fist_down = {
		Root = { -58, 24, 0 }, Waist = { -26, 18, 0 }, Neck = { 40, -20, 0 },
		RightShoulder = { 84, 0, 4 }, RightElbow = { 6, 0, 0 }, LeftShoulder = { -50, 0, -40 }, LeftElbow = { 40, 0, 0 },
		RightHip = { 40, 0, 22 }, RightKnee = { -112, 0, 0 }, RightAnkle = { 30, 0, 0 },
		LeftHip = { 104, 0, -20 }, LeftKnee = { -98, 0, 0 }, LeftAnkle = { 8, 0, 0 },
	},
	cross = {
		Root = { 0, 0, 0 }, Waist = { 4, 0, 0 }, Neck = { 8, 0, 0 },
		RightShoulder = { 96, 30, -12 }, RightElbow = { 112, 0, 0 }, LeftShoulder = { 96, -30, 12 }, LeftElbow = { 112, 0, 0 },
		RightHip = { 4, 0, 14 }, RightKnee = { -12, 0, 0 }, LeftHip = { 4, 0, -14 }, LeftKnee = { -12, 0, 0 },
	},
	power = {
		Root = { 4, 0, 0 }, Waist = { 14, 0, 0 }, Neck = { 14, 0, 0 },
		RightShoulder = { -14, 0, 58 }, RightElbow = { 84, 0, 0 }, LeftShoulder = { -14, 0, -58 }, LeftElbow = { 84, 0, 0 },
		RightHip = { 14, 0, 26 }, RightKnee = { -30, 0, 0 }, LeftHip = { 14, 0, -26 }, LeftKnee = { -30, 0, 0 },
	},
	kneel = { -- one knee down, the fist beside the hip
		Root = { -10, -26, 0 }, Waist = { -10, -16, 0 }, Neck = { 12, 34, 0 },
		RightShoulder = { -34, 0, 24 }, RightElbow = { 112, 0, 0 }, LeftShoulder = { 58, 0, -10 }, LeftElbow = { 40, 0, 0 },
		RightHip = { -8, 0, 8 }, RightKnee = { -84, 0, 0 }, RightAnkle = { -34, 0, 0 },
		LeftHip = { 92, 0, -8 }, LeftKnee = { -90, 0, 0 },
	},
	ready = { -- the last breath before the beam
		Root = { -4, -58, 0 }, Waist = { -10, -24, 0 }, Neck = { 4, 74, 0 },
		RightShoulder = { -36, 0, 26 }, RightElbow = { 118, 0, 0 }, LeftShoulder = { 10, -40, -4 }, LeftElbow = { 104, 0, 0 },
		RightHip = { 6, 0, 26 }, RightKnee = { -56, 0, 0 }, RightAnkle = { 20, 0, 0 }, LeftHip = { 30, 0, -26 }, LeftKnee = { -26, 0, 0 },
	},
	beam = {
		Root = { -24, 18, 0 }, Waist = { -6, 18, 0 }, Neck = { 22, -30, 0 },
		RightShoulder = { 104, 0, -4 }, RightElbow = { 2, 0, 0 }, RightWrist = { 60, 0, 0 }, LeftShoulder = { 96, 0, 8 }, LeftElbow = { 14, 0, 0 }, LeftWrist = { 60, 0, 0 },
		RightHip = { -40, 0, 10 }, RightKnee = { -10, 0, 0 }, RightAnkle = { 24, 0, 0 }, LeftHip = { 66, 0, -8 }, LeftKnee = { -64, 0, 0 },
	},
	-- The spearman
	spear = {
		Root = { -12, 34, 0 }, Waist = { -8, 16, 0 }, Neck = { 8, -44, 0 },
		RightShoulder = { 14, 0, 44 }, RightElbow = { 34, 0, 0 }, LeftShoulder = { 62, 0, -26 }, LeftElbow = { 40, 0, 0 },
		RightHip = { -30, 0, 26 }, RightKnee = { -30, 0, 0 }, RightAnkle = { 24, 0, 0 }, LeftHip = { 58, 0, -20 }, LeftKnee = { -62, 0, 0 },
	},
	hit = {
		Root = { 24, 14, 6 }, Waist = { 26, 0, 0 }, Neck = { 30, 0, 0 },
		RightShoulder = { 40, 0, 62 }, RightElbow = { 30, 0, 0 }, LeftShoulder = { 60, 0, -66 }, LeftElbow = { 44, 0, 0 },
		RightHip = { -4, 0, 18 }, RightKnee = { -46, 0, 0 }, LeftHip = { 46, 0, -16 }, LeftKnee = { -34, 0, 0 },
	},
	bent = {
		Root = { -42, 0, -8 }, Waist = { -34, 0, 0 }, Neck = { -14, 0, 0 },
		RightShoulder = { 66, 0, 40 }, RightElbow = { 40, 0, 0 }, LeftShoulder = { 84, 0, -20 }, LeftElbow = { 58, 0, 0 },
		RightHip = { 26, 0, 20 }, RightKnee = { -66, 0, 0 }, RightAnkle = { 24, 0, 0 }, LeftHip = { 66, 0, -18 }, LeftKnee = { -58, 0, 0 },
	},
	twist = {
		Root = { 4, 60, 10 }, Waist = { 4, 40, 0 }, Neck = { 14, 20, 0 },
		RightShoulder = { 60, 0, 88 }, RightElbow = { 14, 0, 0 }, LeftShoulder = { -10, 0, -70 }, LeftElbow = { 40, 0, 0 },
		RightHip = { 10, 0, 24 }, RightKnee = { -40, 0, 0 }, LeftHip = { 20, 0, -20 }, LeftKnee = { -44, 0, 0 },
	},
	float = {
		Waist = { 26, 0, 0 }, Neck = { 30, 0, 0 },
		RightShoulder = { 120, 0, 54 }, RightElbow = { 24, 0, 0 }, LeftShoulder = { 128, 0, -60 }, LeftElbow = { 36, 0, 0 },
		RightHip = { 20, 0, 14 }, RightKnee = { -58, 0, 0 }, LeftHip = { -14, 0, -16 }, LeftKnee = { -30, 0, 0 },
	},
	flat = {
		Waist = { 4, 0, 0 }, Neck = { 6, 26, 0 },
		RightShoulder = { 20, 0, 72 }, RightElbow = { 20, 0, 0 }, LeftShoulder = { 30, 0, -96 }, LeftElbow = { 34, 0, 0 },
		RightHip = { 4, 0, 16 }, RightKnee = { -14, 0, 0 }, LeftHip = { 34, 0, -12 }, LeftKnee = { -62, 0, 0 },
	},
	fours = {
		Root = { -78, 0, 0 }, Waist = { 6, 0, 0 }, Neck = { 12, 0, 0 },
		RightShoulder = { 92, 0, 12 }, RightElbow = { 10, 0, 0 }, LeftShoulder = { 86, 0, -12 }, LeftElbow = { 20, 0, 0 },
		RightHip = { 82, 0, 10 }, RightKnee = { -96, 0, 0 }, RightAnkle = { -30, 0, 0 }, LeftHip = { 70, 0, -10 }, LeftKnee = { -88, 0, 0 }, LeftAnkle = { -30, 0, 0 },
	},
	slump = {
		Root = { -30, 20, 0 }, Waist = { -40, 0, 0 }, Neck = { -30, 0, 0 },
		RightShoulder = { 50, 0, 20 }, RightElbow = { 34, 0, 0 }, LeftShoulder = { 72, 0, -8 }, LeftElbow = { 24, 0, 0 },
		RightHip = { 44, 0, 20 }, RightKnee = { -112, 0, 0 }, RightAnkle = { 36, 0, 0 }, LeftHip = { 104, 0, -16 }, LeftKnee = { -112, 0, 0 }, LeftAnkle = { 24, 0, 0 },
	},
}

-- Keys: time, pose, x, z, height above the floor, extra turns of the whole body { x, y, z }, and "cut" or an easing.
-- The turns are blended as numbers, so a body can tumble more than half a round.
local FIGHTER = {
	{ 0.00, "guard", 0, -2.0, 0, { 0, 0, 0 } },
	{ 0.95, "guard", 0, -2.05, 0, { 0, 0, 0 } },
	{ 1.09, "wind", 0, -2.1, 0, { 0, 0, 0 } },
	{ 1.19, "punch", 0.1, -2.7, 0, { 0, 0, 0 }, "fast" },
	{ 1.29, "wind", 0.1, -2.7, 0, { 0, 0, 0 } },
	{ 1.39, "hook", 0.1, -3.2, 0, { 0, 0, 0 }, "fast" },
	{ 1.55, "hook", 0.1, -3.1, 0, { 0, 0, 0 } },
	{ 1.76, "wind", -0.4, -0.6, 0, { 0, 0, 0 } },
	{ 1.92, "rush", -0.6, -0.2, 0.3, { 0, 0, 0 }, "fast" },
	{ 2.00, "punch", 0, -3.4, 0, { 0, 0, 0 }, "fast" },
	{ 2.10, "gather", -1.5, 2.5, 0, { 0, 0, 0 }, "fast" },
	{ 2.22, "gather", -1.5, 2.5, 0, { 0, 0, 0 } },
	{ 2.36, "crouch", -1.5, 2.5, 0, { 0, 0, 0 } },
	{ 3.42, "crouch", -1.5, 2.6, 0, { 0, 0, 0 } },
	{ 3.55, "rush", 0, -4.6, 0.3, { 0, 0, 0 }, "fast" },
	{ 3.60, "spin", 0, -5, 0.2, { 0, 0, 0 } },
	{ 3.80, "spin", 0, -5, 0.5, { 0, 720, 0 } },
	{ 3.92, "fist_up", 0, -5, 0.4, { 0, 720, 0 }, "fast" },
	{ 4.05, "fist_up", 0, -5, 0, { 0, 720, 0 } },
	{ 4.17, "fist_up", 0, -4.6, 0, { 0, 720, 0 } },
	{ 4.27, "fist_down", 0, -3.9, 0, { 0, 720, 0 }, "fast" },
	{ 4.50, "fist_down", 0, -3.4, 0, { 0, 720, 0 } },
	{ 4.72, "guard", 0, -1.6, 0.5, { 0, 720, 0 } },
	{ 4.95, "wind", 0, 0, 0, { 0, 720, 0 } },
	{ 5.12, "cross", 0, 0, 0, { 0, 720, 0 } },
	{ 5.45, "cross", 0, 0, 0, { 0, 720, 0 } },
	{ 5.58, "power", 0, 0, 0, { 0, 720, 0 }, "fast" },
	{ 5.96, "power", 0, 0, 0.1, { 0, 720, 0 } },
	-- gone from 6.0 to 7.36; he comes back low, ready
	{ 7.30, "cross", 0, 0, 0, { 0, 720, 0 }, "cut" },
	{ 7.52, "cross", 0, 0, 0, { 0, 720, 0 } },
	{ 7.66, "kneel", 0, 0, 0, { 0, 720, 0 } },
	{ 8.70, "kneel", 0, 0, 0, { 0, 720, 0 } },
	{ 8.92, "ready", 0, 0.1, 0, { 0, 720, 0 } },
	{ 9.09, "ready", 0, 0.4, 0, { 0, 720, 0 } },
	{ 9.15, "beam", 0, 0, 0, { 0, 720, 0 }, "fast" },
	{ 9.72, "beam", 0, 0.7, 0, { 0, 720, 0 } },
	{ 10.05, "wind", 0, 0.6, 0, { 0, 720, 0 } },
	{ 10.40, "guard", 0, 0.5, 0, { 0, 720, 0 } },
	{ 12.10, "guard", 0, 0.5, 0, { 0, 720, 0 } },
}
-- He looks at the fighter, so his forward is +Z. { yaw, pitch } of the spear is seen from himself; 0 points ahead.
local SPEARMAN = {
	{ 0.00, "spear", 0, -6.0, 0, { 0, 0, 0 }, nil, { 160, -24 } },
	{ 1.18, "spear", 0, -6.0, 0, { 0, 0, 0 }, nil, { 160, -24 } },
	{ 1.26, "hit", 0, -6.1, 0, { 0, 0, 0 }, "fast", { 120, 10 } },
	{ 1.38, "bent", 0, -6.5, 0, { 0, 0, 0 }, nil, { 100, 0 } },
	{ 1.46, "hit", 0, -7.2, 0, { 0, 0, 0 }, "fast", { 100, 40 } },
	{ 1.75, "hit", 0, -8.0, 0, { 0, 0, 0 }, nil, { 90, 50 } },
	{ 1.98, "spear", 0, -8.0, 0, { 0, 0, 0 }, nil, { 110, 10 } },
	{ 2.10, "twist", 0, -9.2, 0, { 0, 60, 0 }, "fast", { 80, 0 } },
	{ 2.28, "bent", 0, -9.6, 0, { 0, 20, 0 }, nil, { 120, -10 } },
	{ 2.41, "bent", 0, -9.4, 0, { 0, 0, 0 }, nil, { 120, -10 } },
	{ 2.47, "hit", 0.2, -9.8, 0, { 0, 0, 0 }, "fast", { 90, 10 } },
	{ 2.56, "twist", -0.2, -9.2, 0, { 0, 90, 0 }, "fast", { 90, 0 } },
	{ 2.66, "bent", 0.2, -9.6, 0, { 0, 150, 0 }, "fast", { 90, 10 } },
	{ 2.80, "bent", 0, -9.6, 0, { 0, 180, 0 }, nil, { 90, 0 } },
	{ 2.92, "float", 0, -12.4, 7.2, { 50, 240, 0 }, "fast", { 90, 70 } },
	{ 3.30, "float", 0, -14.2, 8.4, { 96, 270, 0 }, nil, { 90, 80 } },
	{ 3.38, "float", 0, -14.4, 8.0, { 104, 270, 0 }, nil, { 90, 80 } },
	{ 3.44, "flat", 0.5, -12, 0.1, { 90, 270, 0 }, "fast", { 20, 0 } },
	{ 3.54, "flat", 0.5, -11.6, 0.9, { 90, 270, 0 }, nil, { 20, 0 } },
	{ 3.66, "flat", 0.4, -10.8, 0, { 90, 262, 0 }, nil, { 20, 0 } },
	{ 4.26, "flat", 0.4, -10.6, 0, { 90, 262, 0 }, nil, { 20, 0 } },
	{ 4.36, "float", 0.6, -9.6, 3.4, { 180, 270, 60 }, "fast", { 60, 60 } },
	{ 4.62, "float", 0.6, -10.6, 4.4, { 300, 270, 100 }, nil, { 90, -20 } },
	{ 4.92, "flat", 0.5, -12.4, 0, { 450, 270, 0 }, "fall", { 10, 0 } },
	{ 5.02, "flat", 0.5, -12.6, 0.5, { 450, 272, 0 }, nil, { 10, 0 } },
	{ 5.14, "flat", 0.5, -12.6, 0, { 450, 274, 0 }, nil, { 10, 0 } },
	{ 5.74, "flat", 0.5, -12.6, 0, { 450, 274, 0 }, nil, { 10, 0 } },
	{ 6.02, "fours", 0.5, -12.0, 0, { 360, 300, 0 }, nil, { 20, 0 } },
	{ 6.26, "slump", 0.5, -11.4, 0, { 360, 340, 0 }, nil, { 70, 10 } },
	{ 6.46, "twist", 0.5, -11.0, 0, { 360, 330, 0 }, nil, { 60, 20 } },
	{ 6.72, "spear", 0.5, -11.0, 0, { 360, 360, 0 }, nil, { 160, -24 } },
	{ 6.91, "spear", 0.5, -11.0, 0, { 360, 360, 0 }, nil, { 160, -24 } },
	{ 6.98, "hit", 0.4, -11.6, 0, { 360, 390, 0 }, "fast", { 110, 10 } },
	{ 7.08, "twist", 0.6, -11.1, 0, { 360, 350, 0 }, "fast", { 100, 0 } },
	{ 7.18, "bent", 0.4, -11.4, 0, { 360, 400, 0 }, "fast", { 110, 10 } },
	{ 7.32, "hit", 0.5, -11.2, 0, { 360, 370, 0 }, "fast", { 100, 20 } },
	{ 7.56, "spear", 0.5, -11.0, 0, { 360, 360, 0 }, nil, { 160, -24 } },
	{ 7.96, "spear", 0.5, -11.0, 0, { 360, 360, 0 }, nil, { 160, -24 } },
	{ 8.02, "hit", 0.4, -11.4, 0, { 360, 340, 0 }, "fast", { 120, 10 } },
	{ 8.10, "twist", 0.6, -11.0, 0, { 360, 400, 0 }, "fast", { 100, 30 } },
	{ 8.18, "bent", 0.4, -11.3, 0, { 360, 330, 0 }, "fast", { 110, -10 } },
	{ 8.26, "hit", 0.6, -11.0, 0, { 360, 380, 0 }, "fast", { 80, 20 } },
	{ 8.34, "twist", 0.4, -11.3, 0, { 360, 320, 0 }, "fast", { 120, 10 } },
	{ 8.42, "hit", 0.5, -11.0, 0, { 360, 390, 0 }, "fast", { 90, 0 } },
	{ 8.52, "bent", 0.5, -11.2, 0, { 360, 350, 0 }, "fast", { 110, 10 } },
	{ 8.74, "bent", 0.5, -11.2, 0, { 360, 360, 0 }, nil, { 130, -14 } },
	{ 8.98, "slump", 0.5, -11.2, 0, { 360, 360, 0 }, nil, { 60, -4 } },
	{ 9.17, "slump", 0.5, -11.2, 0, { 360, 360, 0 }, nil, { 60, -4 } },
	{ 9.34, "float", 0.4, -15, 1.6, { 470, 360, 20 }, "fast", { 60, 20 } },
	{ 9.62, "float", 0.6, -19, 3.0, { 640, 370, 40 }, nil, { 40, 60 } },
	{ 9.92, "flat", 0.6, -20, 0, { 810, 372, 0 }, "fall", { 20, 0 } },
	{ 10.02, "flat", 0.6, -20.2, 0.35, { 810, 374, 0 }, nil, { 20, 0 } },
	{ 10.14, "flat", 0.6, -20.3, 0, { 810, 376, 0 }, nil, { 20, 0 } },
	{ 12.10, "flat", 0.6, -20.3, 0, { 810, 376, 0 }, nil, { 20, 0 } },
}
-- Afterimages: from, until, pose, x, z, height, yaw, how far it drifts { x, y, z }
local GHOSTS = {
	{ 2.06, 2.34, "power", -1.5, 2.5, 0, 0, { 0, 0.4, 0 } },
	{ 2.42, 2.76, "rush", 0.6, -5.4, 0.4, 0, { 0, 0, -1.4 } },
	{ 2.52, 2.86, "kick", 3.4, -6.4, 0.2, 40, { -0.6, 0, -0.8 } },
	{ 2.60, 2.92, "punch", 3.2, -11.0, 0, 130, { -0.5, 0, 0.6 } },
	{ 2.66, 2.96, "hook", -2.8, -7.4, 0, -40, { 0.5, 0, -0.5 } },
	{ 2.72, 3.00, "kick", -1.6, -12.6, 0.3, 200, { 0.3, 0, 0.5 } },
	{ 2.86, 3.26, "rise", -0.4, -7.4, 0.8, 0, { 0, 1.2, 0 } },
	{ 2.98, 3.20, "spread", 0, -19.0, 5.6, 150, { 0, 0.3, 0 } },
	{ 3.18, 3.36, "axe_up", 0, -19.0, 5.9, 165, { 0, 0.3, 1.2 } },
	{ 3.34, 3.56, "axe_down", 0, -17.6, 5.6, 175, { 0, -0.6, 0.8 } },
}
for i, dash in DASHES do
	local t, ax, _, az, bx, _, bz = table.unpack(dash)
	local yaw = math.deg(math.atan2(-(bx - ax), -(bz - az)))
	-- He stops at the end of each streak, and falls apart into the sparks that Snowflake leaves there.
	table.insert(GHOSTS, { t + 0.09, t + 0.62, ({ "rush", "kick", "punch", "hook" })[i % 4 + 1], bx, bz, 0.2, yaw, { (bx - ax) * 0.03, 0, (bz - az) * 0.03 } })
	if i == 1 then
		table.insert(GHOSTS, { t - 0.12, t + 0.2, "rush", ax, az, 0.2, yaw, { 0, 0, 0 } })
	end
end

-- Bodies -------------------------------------------------------------------------------------------

local function angles(v): CFrame
	return CFrame.Angles(math.rad(v[1]), math.rad(v[2]), math.rad(v[3]))
end

local JOINTS = {} -- parents before children: { name, parent part, child part, offset, offset }
do
	local open, seen = { "HumanoidRootPart" }, {}
	while #open > 0 do
		local name = table.remove(open, 1) :: string
		for _, joint in BODY:GetDescendants() do
			local from, to = joint:GetAttribute("From"), joint:GetAttribute("To")
			if from == name and not seen[to] then
				seen[to] = true
				table.insert(JOINTS, { joint.Name, from, to, joint:GetAttribute("C0"), joint:GetAttribute("C1"):Inverse() })
				table.insert(open, to)
			end
		end
	end
end

-- Poses in which both feet carry the body. The higher leg is stretched, and the soles laid flat, when the module loads.
local STANDS = { "guard", "wind", "punch", "hook", "gather", "fist_up", "fist_down", "cross", "power", "ready", "beam", "spear", "hit", "bent", "twist" }
do
	local function reach(v, side: string): number
		local hip = (v.Root and v.Root[1] or 0) + v[side .. "Hip"][1]
		return 1.75 * math.cos(math.rad(hip)) + 1.7 * math.cos(math.rad(hip + v[side .. "Knee"][1]))
	end
	for _, name in STANDS do
		local v = POSE[name]
		local side = if reach(v, "Left") < reach(v, "Right") then "Left" else "Right"
		local other = if side == "Left" then "Right" else "Left"
		local hip, knee = v[side .. "Hip"], v[side .. "Knee"]
		for _ = 1, 60 do
			if reach(v, side) >= reach(v, other) - 0.04 then
				break
			elseif knee[1] < -6 then
				knee[1] += 2
			else
				hip[1] *= 0.94
			end
		end
		for _, leg in { "Left", "Right" } do
			local slope = (v.Root and v.Root[1] or 0) + v[leg .. "Hip"][1] + v[leg .. "Knee"][1]
			v[leg .. "Ankle"] = { math.clamp(-slope, -40, 45), 0, 0 }
		end
	end
end

local TURNS = {} -- pose name -> joint name -> CFrame
for name, pose in POSE do
	local turns = {}
	for _, joint in JOINTS do
		turns[joint[1]] = if pose[joint[1]] then angles(pose[joint[1]]) else CFrame.identity
	end
	TURNS[name] = turns
end

local function newBody(ghost: boolean)
	local model = BODY:Clone()
	model.Name = if ghost then "Afterimage" else "Body"
	local parts, list = {}, {}
	for _, part in model:GetChildren() do
		if part:IsA("BasePart") then
			if ghost then
				part.Material = Enum.Material.Neon -- a body of light; the outline keeps its shape readable
				part.Color = GOLD
				part.CastShadow = false
			else
				part.Color = GREY
			end
			parts[part.Name] = part
			table.insert(list, part)
		end
	end
	local outline
	if ghost then
		outline = Instance.new("Highlight")
		outline.FillColor, outline.OutlineColor = GOLD, Color3.fromRGB(255, 252, 226)
		outline.DepthMode = Enum.HighlightDepthMode.Occluded
		outline.Parent = model
	end
	return { model = model, parts = parts, list = list, outline = outline }
end

local function lowest(part: BasePart, at: CFrame): number
	local half = part.Size / 2
	return at.Y - math.abs(at.RightVector.Y) * half.X - math.abs(at.UpVector.Y) * half.Y - math.abs(at.LookVector.Y) * half.Z
end

-- Places a body. `joints` gives the turn of each joint; the lowest part ends up `lift` above the floor.
local function put(body, x: number, z: number, lift: number, turn: CFrame, joints, at: CFrame)
	local frames = { HumanoidRootPart = CFrame.new(x, 0, z) * turn }
	local low = math.huge
	for _, joint in JOINTS do
		local frame = frames[joint[2]] * joint[4] * joints[joint[1]] * joint[5]
		frames[joint[3]] = frame
		low = math.min(low, lowest(body.parts[joint[3]], frame))
	end
	local up = at * CFrame.new(0, FLOOR + lift - low, 0)
	for name, frame in frames do
		local part = body.parts[name]
		if part then
			part.CFrame = up * frame
		end
	end
	return frames, up
end

local EASE = {
	fast = function(t) return 1 - (1 - t) ^ 3 end,
	fall = function(t) return t * t end,
	smooth = function(t) return t * t * (3 - 2 * t) end,
}

-- Where an actor is at a moment: x, z, height, turn, joints, spear
local function sample(track, time: number)
	local i = 1
	while track[i + 2] and track[i + 1][1] <= time do
		i += 1
	end
	local a, b = track[i], track[i + 1]
	local share = math.clamp((time - a[1]) / (b[1] - a[1]), 0, 1)
	if b[7] == "cut" then
		share = if share >= 1 then 1 else 0
	else
		share = EASE[b[7] or "smooth"](share)
	end
	local function mix(p: number, q: number): number
		return p + (q - p) * share
	end
	local joints = {}
	local from, to = TURNS[a[2]], TURNS[b[2]]
	for name, turn in from do
		joints[name] = turn:Lerp(to[name], share)
	end
	local ta, tb = a[6], b[6]
	local turn = { mix(ta[1], tb[1]), mix(ta[2], tb[2]), mix(ta[3], tb[3]) }
	local spear = a[8] and { mix(a[8][1], b[8][1]), mix(a[8][2], b[8][2]) }
	return mix(a[3], b[3]), mix(a[4], b[4]), mix(a[5], b[5]), turn, joints, spear
end

-- Yaw first, then the tumble, so that lying down and turning on the floor stay independent.
local function facing(turn, yaw: number): CFrame
	return CFrame.Angles(0, math.rad(turn[2] + yaw), 0) * CFrame.Angles(math.rad(turn[1]), 0, math.rad(turn[3]))
end

local function setGlow(body, amount: number)
	for _, part in body.list do
		part.Transparency = 1 - 0.45 * amount
	end
	body.outline.FillTransparency = 1 - 0.25 * amount
	body.outline.OutlineTransparency = 1 - 0.85 * amount
end

-- The stage ----------------------------------------------------------------------------------------

local STAGE_LIGHT = {
	Ambient = Color3.fromRGB(58, 57, 64), OutdoorAmbient = Color3.fromRGB(58, 57, 64), Brightness = 2.1, ClockTime = 11, GeographicLatitude = 60,
	EnvironmentDiffuseScale = 0, EnvironmentSpecularScale = 0, ExposureCompensation = 0, GlobalShadows = true, ShadowSoftness = 0.35,
	ColorShift_Top = Color3.new(0, 0, 0),
}

-- How much of the light is left: it gets darker during the storm of comets and goes out at the end.
local function daylight(time: number): number
	local function ramp(from: number, to: number): number
		return EASE.smooth(math.clamp((time - from) / (to - from), 0, 1))
	end
	return (1 - 0.62 * ramp(7.7, 8.1) * (1 - ramp(9.1, 9.16))) * (1 - ramp(11.45, 11.95))
end

local function dim(time: number)
	local share = daylight(time)
	Lighting.Brightness = STAGE_LIGHT.Brightness * share
	Lighting.Ambient = Color3.new():Lerp(STAGE_LIGHT.Ambient, share)
	Lighting.OutdoorAmbient = Lighting.Ambient
end

local function setStage()
	local undo = {}
	local function change(object: any, values)
		for name, value in values do
			local before = object[name]
			table.insert(undo, function()
				object[name] = before
			end)
			object[name] = value
		end
	end
	change(Lighting, STAGE_LIGHT)
	for _, child in Lighting:GetChildren() do
		if child:IsA("Atmosphere") then
			change(child, { Density = 0, Haze = 0, Glare = 0 })
		elseif child:IsA("BloomEffect") then
			change(child, { Intensity = 0.9, Size = 28, Threshold = 1.6 })
		elseif child:IsA("DepthOfFieldEffect") or child:IsA("SunRaysEffect") then
			change(child, { Enabled = false })
		end
	end
	for _, gui in Players.LocalPlayer:WaitForChild("PlayerGui"):GetChildren() do
		if gui:IsA("ScreenGui") and gui.Enabled then
			change(gui, { Enabled = false })
		end
	end
	return function()
		for i = #undo, 1, -1 do
			pcall(undo[i])
		end
	end
end

-- Playing ------------------------------------------------------------------------------------------

local cast = nil
local function getCast()
	if not cast then
		local spear = script:WaitForChild("Spear"):Clone()
		cast = { fighter = newBody(false), spearman = newBody(false), glow = newBody(true), light = newBody(true), spear = spear, ghosts = {} }
		for i in GHOSTS do
			cast.ghosts[i] = newBody(true)
		end
	end
	return cast
end

local function show(model: Instance, visible: boolean, folder: Instance)
	local parent = if visible then folder else nil
	if model.Parent ~= parent then
		model.Parent = parent
	end
end

local function pose(folder: Instance, time: number, at: CFrame)
	local all = getCast()
	-- The fighter; he is only light and speed between 6.0 and 7.36
	local here = time < 6.0 or time >= 7.36
	show(all.fighter.model, here, folder)
	local x, z, lift, turn, joints = sample(FIGHTER, time)
	if here then
		put(all.fighter, x, z, lift, facing(turn, 0), joints, at)
	end
	-- His outline glows while he charges, and once more before the beam
	local glow = 0
	if time > 5.5 and time < 6.0 then
		glow = math.min(1, (time - 5.5) / 0.06)
	elseif time > 8.62 and time < 9.6 then
		glow = 0.8 * math.min(1, (time - 8.62) / 0.4) * math.min(1, (9.6 - time) / 0.4)
	elseif time > 3.55 and time < 4.2 then
		glow = 0.6 * math.min(1, (time - 3.55) / 0.1) * math.min(1, (4.2 - time) / 0.2)
	end
	show(all.glow.model, glow > 0, folder)
	if glow > 0 then
		put(all.glow, x, z, lift, facing(turn, 0), joints, at)
		setGlow(all.glow, glow)
	end

	-- The spearman, who ends as light
	local gone = math.clamp((time - 10.75) / 0.45, 0, 1)
	show(all.spearman.model, gone < 1, folder)
	show(all.spear, gone < 1, folder)
	local sx, sz, slift, sturn, sjoints, spear = sample(SPEARMAN, time)
	local frames, up = put(all.spearman, sx, sz, slift, facing(sturn, 180), sjoints, at)
	for _, part in all.spearman.list do
		part.Transparency = gone
	end
	for _, part in all.spear:GetDescendants() do
		if part:IsA("BasePart") then
			part.Transparency = gone
		end
	end
	local grip = (up * frames.RightHand).Position
	local lying = math.abs(math.cos(math.rad(sturn[1]))) < 0.5 and slift < 1.2
	local way = CFrame.Angles(0, math.rad(sturn[2] + 180 - spear[1]), 0) * CFrame.Angles(math.rad(spear[2]), 0, 0)
	local floor = (at * CFrame.new(0, FLOOR, 0)).Y + 0.15
	if lying then
		grip = Vector3.new(grip.X, floor, grip.Z)
	end
	-- Keep both ends out of the floor
	local pivot = CFrame.new(grip) * at.Rotation * way
	local tip = pivot * Vector3.new(0, 0, -5.6)
	if tip.Y < floor then
		local pitch = math.asin(math.clamp((floor - grip.Y) / 5.6, -1, 1))
		pivot = CFrame.new(grip) * at.Rotation * CFrame.Angles(0, math.rad(sturn[2] + 180 - spear[1]), 0) * CFrame.Angles(pitch, 0, 0)
	end
	all.spear:PivotTo(pivot)
	local shine = math.clamp((time - 10.5) / 0.3, 0, 1) * (1 - math.clamp((time - 11.0) / 0.5, 0, 1))
	show(all.light.model, shine > 0, folder)
	if shine > 0 then
		put(all.light, sx, sz, slift, facing(sturn, 180), sjoints, at)
		setGlow(all.light, shine)
	end

	for i, ghost in GHOSTS do
		local body = all.ghosts[i]
		local t = (time - ghost[1]) / (ghost[2] - ghost[1])
		local visible = t >= 0 and t < 1
		show(body.model, visible, folder)
		if visible then
			local drift = ghost[8]
			local far = 1 - (1 - t) ^ 2
			put(body, ghost[4] + drift[1] * far, ghost[5] + drift[3] * far, ghost[6] + drift[2] * far, CFrame.Angles(0, math.rad(ghost[7]), 0), TURNS[ghost[3]], at)
			setGlow(body, math.min(1, t / 0.08) * (1 - math.clamp((t - 0.45) / 0.55, 0, 1)))
		end
	end
end

local function effect()
	return require(ReplicatedStorage:WaitForChild("Snowflake"):WaitForChild("fighter_duel"))
end

function Duel.preload()
	getCast()
	effect():preload()
end

function Duel.stop()
	if Duel.playing then
		Duel.playing()
	end
end

-- Plays the whole scene. `pause` holds one moment, `speed` slows it down, `camera = false` leaves the camera alone.
function Duel.play(options: { pause: number?, speed: number?, camera: boolean?, done: (() -> ())? }?)
	Duel.stop()
	local o: any = options or {}
	local speed, pause = o.speed or 1, o.pause
	Duel.preload()
	local folder = Instance.new("Folder")
	folder.Name = "FighterDuel"
	folder.Parent = Workspace
	-- Hides the sky behind the far edge of the floor when the camera shakes
	local backdrop = Instance.new("Part")
	backdrop.Name, backdrop.Size, backdrop.CFrame = "Backdrop", Vector3.new(4, 700, 2040), ARENA * CFrame.new(-600, 300, 0)
	backdrop.Anchored, backdrop.CanCollide, backdrop.CanTouch, backdrop.CanQuery, backdrop.CastShadow = true, false, false, false, false
	backdrop.Material, backdrop.Color = Enum.Material.Neon, Color3.fromRGB(17, 16, 24)
	backdrop.Parent = folder
	local restore = setStage()
	local time = pause or 0
	local connection
	local handle
	local function finish()
		Duel.playing = nil
		connection:Disconnect()
		-- The effect first: it gives back the light and the camera as it found them.
		handle.stop()
		restore()
		if cast then
			for _, body in { cast.fighter, cast.spearman, cast.glow, cast.light } do
				body.model.Parent = nil
			end
			cast.spear.Parent = nil
			for _, body in cast.ghosts do
				body.model.Parent = nil
			end
		end
		folder:Destroy()
		if o.done then
			o.done()
		end
	end
	pose(folder, time, ARENA)
	dim(time)
	handle = effect():play(ARENA, { speed = speed, time = pause, pause = pause, camera = o.camera })
	connection = RunService.RenderStepped:Connect(function(dt)
		if not pause then
			time += dt * speed -- the same steps as the effect, so both stay together
		end
		if time >= LENGTH then
			finish()
		else
			pose(folder, time, ARENA)
			dim(time)
		end
	end)
	Duel.playing = finish
end

return Duel
