-- Exercise imported meter methods against the standalone host, without a WoW client.
local addon, env = ...
local function noop() end
local meter = setmetatable({ windows = {} }, { __index = assert(addon.DamageMeter) })
local inside, updates = true, 0
local frame = {
	index = 1,
	IsMouseOver = function() return inside end,
	SetShown = noop,
	empty = { SetShown = noop },
}
meter.windows[1] = frame
function meter:UpdateWindowAlpha() updates = updates + 1 end
meter.UpdateResizeControls = noop

-- Leaving a child row while the cursor is still inside the window keeps the hover.
assert(not env.MouseIsOver)
meter:SetWindowHover(1, true)
meter:SetWindowHover(1, false)
assert(frame._damageMeterMouseOver and updates == 1, "hover lost between rows")
meter.historyHoverOwner = frame
assert(meter:IsHistoryHoverMenuHovered())
inside = false
meter:SetWindowHover(1, false)
assert(not frame._damageMeterMouseOver and updates == 2, "hover stuck after leaving window")
assert(not meter:IsHistoryHoverMenuHovered())
assert(addon.functions.MouseIsOver(nil) == false)
assert(addon.functions.MouseIsOver({}) == false)
function frame:IsMouseOver(top, bottom, left, right)
	return top == 1 and bottom == 2 and left == 3 and right == 4
end
assert(addon.functions.MouseIsOver(frame, 1, 2, 3, 4))
env.MouseIsOver = function(owner, top, bottom, left, right)
	return owner == frame and top == 4 and bottom == 3 and left == 2 and right == 1
end
assert(addon.functions.MouseIsOver(frame, 4, 3, 2, 1))
env.MouseIsOver = nil

-- Follow the live damage row path all the way to the status bar. Only substitute
-- the session input and UI operations, never the standalone host helpers.
local amount, maximum
local row = {
	bar = {
		SetMinMaxValues = function(_, low, high) assert(low == 0); maximum = high end,
		SetValue = function(_, value) amount = value end,
		SetStatusBarColor = noop,
	},
	name = { SetTextColor = noop, SetText = noop },
	rank = { SetTextColor = noop, SetText = noop },
	value = { SetTextColor = noop, SetText = noop },
	IsShown = function() return true end,
}
frame.rows = { row }
meter.isInRaid = true
function meter:BuildWindowRefreshState()
	return { visible = true, damageMeterType = "DamageDone", config = { showIcons = false, abbreviation = "none" } }
end
function meter:EnsureWindow() return frame end
function meter:IsPaused() return false end
function meter:GetSessionForState()
	return { maxAmount = 100, totalAmount = 100, combatSources = { { name = "Player", totalAmount = 42, amountPerSecond = 7 } } }
end
function meter:GetRowColorState() return { r = 1, g = 1, b = 1, a = 1 } end
for _, method in ipairs({
	"ClearPreviewTooltip", "IsReportDataAvailable", "ApplyWindowStyle", "UpdateHeader", "ApplyRowValueWidth",
	"ApplyBarBackground", "ApplyRowBorder", "ApplyIconBorder", "ApplyBarBorder", "ApplyRankText", "RefreshSourceTooltip",
}) do meter[method] = noop end
meter:RefreshWindow(1, {}, {}, true)
assert(amount == 42 and maximum == 100, "live damage row was not refreshed")
print("Standalone hover and live damage rows passed")
