-- SPDX-License-Identifier: Apache-2.0
local FIRST = "ae884d96-b5d9-425a-9d72-d6adc5e80001"
local SECOND = "ae884d96-b5d9-425a-9d72-d6adc5e80002"
local THIRD = "cc217505-cbae-4aaf-875a-52097cc4cc86"
local FORM, RESTART, USE, LAUNCH, OVERVIEW, BRAKE = 0, 1, 2, 3, 4, 5

local function grounded(self)
    for _, contact in kagami.contacts(self) do
        if not contact.sensor and contact.phase ~= "Exit" and contact.normal[2] < -0.3 then
            return true
        end
    end
    return false
end

local function close(position, z, distance)
    return math.abs(position[1]) < 2.1 and math.abs(position[3] - z) < distance
        and position[2] > 0
end

local function openGate()
    local gate = kagami.find("course gate")
    local p = kagami.get(gate, "Transform").position
    kagami.teleport(gate, {position = {p[1], -50, p[3]}})
end

local function launch(self, heading, power)
    kagami.impulse(self, {-math.sin(heading) * power, 32, -math.cos(heading) * power})
end

function tick(self)
    local second = kagami.find("second-course") ~= nil
    local state = kagami.get(self, "ScriptState").values
    if kagami.pressed(RESTART) then
        kagami.load_level(if second then SECOND else FIRST)
        return
    end
    if kagami.pressed(OVERVIEW) then
        local overview = kagami.find("overview")
        kagami.set(overview, "VirtualCamera", {
            active = 1 - kagami.get(overview, "VirtualCamera").active,
        })
    end
    if state[6] ~= 0 then
        if kagami.pressed(USE) then
            kagami.load_level(if second then THIRD else SECOND)
        end
        return
    end

    local position = kagami.get(self, "Transform").position
    local z = position[3]
    local contact = grounded(self)
    local step = state[4]
    if position[2] < -9 then
        local retry = kagami.find("retry-" .. state[3])
        local point = kagami.get(retry, "Transform").position
        kagami.teleport(self, {position = point, rotation = {0, 0, 0, 1}})
        state[1], state[5] = 0, state[5] + 1
        if second and (step == 2 or step == 4) then
            state[4] -= 1
        end
        kagami.set(self, "ScriptState", {values = state})
        return
    end

    if step == 0 and contact and kagami.pressed(USE)
        and close(position, if second then -22 else -18, 2.7) then
        openGate()
        state[3], state[4] = 2, 1
    elseif second and contact then
        if (step == 1 or step == 3) and close(position, if step == 1 then -44 else -69, 2.2) then
            state[3] = if step == 1 then 3 else 6
            if state[2] == 0 and kagami.pressed(LAUNCH) then
                launch(self, state[1], if step == 1 then 27 else 30)
                state[4], state[8] = step + 1, kagami.tick()
                kagami.set(self, "ScriptState", {values = state})
                return
            end
        elseif (step == 2 or step == 4) and kagami.tick() - state[8] > 12 then
            if z < (if step == 2 then -51 else -77) then
                state[3], state[4] = if step == 2 then 4 else 5, step + 1
            elseif z > (if step == 2 then -46 else -71) then
                state[4] -= 1
            end
        end
    end

    if contact and z < (if second then -105 else -59) and math.abs(position[1]) < 3
        and state[4] == (if second then 5 else 1) then
        state[4], state[6] = if second then 6 else 2, 1
        kagami.set(self, "ScriptState", {values = state})
        return
    end

    if kagami.pressed(FORM) then
        local target = if state[2] == 0 then "cube-form" else "roller-form"
        if kagami.copy_body_form(self, kagami.find(target)) then
            state[2] = 1 - state[2]
        end
    elseif contact then
        local yaw = -kagami.axis(1) * 1.65 * kagami.dt
        if yaw ~= 0 and kagami.turn_body(self, yaw) then
            state[1] = (state[1] + yaw) % (2 * math.pi)
        end
        local velocity = kagami.body_velocity(self)
        local angular = velocity.angular
        if kagami.held(BRAKE) then
            kagami.impulse(self, {-velocity.linear[1], 0, -velocity.linear[3]})
            kagami.angular_impulse(self, {-.1 * angular[1], -.1 * angular[2], -.1 * angular[3]})
        else
            local axis = kagami.axis(0)
            if axis ~= 0 then
                local x, zRoll = -math.cos(state[1]), math.sin(state[1])
                local along = x * angular[1] + zRoll * angular[3]
                local target = axis * (if state[2] == 0 then 9 else 7)
                local drive = (if state[2] == 0 then 24 else 60) * kagami.dt
                local gain = if state[2] == 0 then .06 else .16
                local impulse = math.clamp((target - along) * gain, -drive, drive)
                kagami.angular_impulse(self, {x * impulse, 0, zRoll * impulse})
            end
        end
    end
    kagami.set(kagami.find("camera"), "CameraRig", {yaw = state[1]})
    kagami.set(self, "ScriptState", {values = state})
end
