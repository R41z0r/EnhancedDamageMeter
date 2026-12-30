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

-- Use the same native menu entry points as the client and exercise the handlers
-- from the packaged meter with no parent menu provider.
local function description()
	local root = { items = {} }
	function root:SetTag(tag) self.tag = tag end
	function root:CreateButton(label, action)
		local item = description()
		item.label, item.action = label, action
		self.items[#self.items + 1] = item
		return item
	end
	function root:CreateRadio(label, _, select, data)
		return self:CreateButton(label, function() select(data) end)
	end
	root.CreateDivider = noop
	root.CreateTitle = noop
	return root
end
local opened
local function showMenu(owner, root, anchor)
	if opened and not opened.closed then opened:Close() end
	local menu = { owner = owner, root = root, anchor = anchor }
	function menu:SetClosedCallback(callback) self.onClose = callback end
	function menu:IsMouseOver() return self.hovered == true end
	function menu:Close()
		assert(not self.closed, "menu closed twice")
		self.closed = true
		if self.onClose then self.onClose(self) end
	end
	opened = menu
	return menu
end
local mixin = {}
env.MenuVariants = { GetDefaultContextMenuMixin = function() return mixin end }
env.MenuUtil = {
	CreateRootMenuDescription = function(value) assert(value == mixin); return description() end,
	CreateContextMenu = function(owner, generator)
		local root = description()
		generator(owner, root)
		return showMenu(owner, root)
	end,
}
local manager = { OpenMenu = function(_, ...) return showMenu(...) end }
env.Menu = { GetManager = function() return manager end }
env.AnchorUtil = {
	CreateAnchor = function(from, owner, to, x, y)
		assert(from == "TOPRIGHT" and to == "BOTTOMRIGHT" and x == 0 and y == -2)
		return owner
	end,
}
local timers = {}
local originalAfter = env.C_Timer.After
env.C_Timer.After = function(_, callback) timers[#timers + 1] = callback end
function meter:IsWindowEnabled(index) return index == 1 end
function meter:GetEffectiveSessionID() return nil end
function meter:GetEffectiveSessionType() return "current" end
function meter:GetAvailableCombatSessions() return { { sessionID = 7, name = "Test combat" } } end
local selection
function meter:SetTemporarySessionID(index, id, name) selection = { index, id, name } end
meter:OpenHistoryMenu(frame, 1, false)
assert(opened and not opened.anchor and opened.root.tag == "MENU_EDM_DAMAGE_METER_HISTORY", "click history did not open")
opened.root.items[1].action()
assert(selection[1] == 1 and selection[2] == 7 and selection[3] == "Test combat", "history did not select the combat")
meter:OpenHistoryMenu(frame, 1, true)
assert(opened.anchor == frame and meter.historyHoverMenu == opened, "hover history did not open at the window")
opened.hovered = true
assert(table.remove(timers, 1))()
assert(not opened.closed, "hover history closed under the cursor")
opened.hovered = false
assert(table.remove(timers, 1))()
assert(opened.closed and not meter.historyHoverMenu, "hover history did not close on leave")
meter:OpenHistoryMenu(frame, 1, true)
opened:Close()
assert(not meter.historyHoverMenu and not meter.historyHoverOwner, "native close left stale history state")
assert(table.remove(timers, 1))()
env.C_Timer.After = originalAfter

local function widget(_, name)
	return setmetatable({
		CreateFontString = function() return widget() end,
		GetName = function() return name end,
		SetScript = function(self, script, callback) self[script] = callback end,
	}, { __index = function() return noop end })
end
local originalCreateFrame, originalLibStub = env.CreateFrame, env.LibStub
env.CreateFrame, env.UISpecialFrames = widget, {}
local live = addon.DamageMeter
local originalChannels, originalChannelSetter = live.GetAvailableReportChannels, live.SetReportDialogChannel
function live:GetAvailableReportChannels() return { { chatType = "SAY" } } end
function live:SetReportDialogChannel(dialog, chatType) dialog.selectedChatType = chatType end
local dialog = live:EnsureReportDialog()
dialog.channelButton:OnClick()
assert(opened.owner == dialog.channelButton and #opened.root.items == 1, "report channel picker did not open")
opened.root.items[1].action()
assert(dialog.selectedChatType == "SAY", "report channel was not selected")
live.GetAvailableReportChannels, live.SetReportDialogChannel = originalChannels, originalChannelSetter
live.reportDialog = nil

env.LibStub = function(name, ...)
	if name == "LibDataBroker-1.1" then return { NewDataObject = function(_, _, object) return object end } end
	return originalLibStub(name, ...)
end
local originalBrokerState = live.UpdateBrokerState
live.UpdateBrokerState = noop
live:RegisterDataBroker()
live.dataBrokerObject.OnClick(frame, "RightButton")
assert(opened.owner == frame and #opened.root.items > 1, "launcher menu did not open")
live.UpdateBrokerState, live.dataBrokerObject = originalBrokerState, nil
env.CreateFrame, env.LibStub = originalCreateFrame, originalLibStub
print("Standalone history, report channel and launcher menus passed")
