-- SPDX-License-Identifier: Apache-2.0
local ROLL, YAW = 0, 1
local FORM, RESTART = 0, 1
local START = {0, 0.53, 2}

function tick(self)
    local state = kagami.get(self, "ScriptState").values
    local pose = kagami.get(self, "Transform")
    if kagami.pressed(RESTART) or pose.position[2] < -4 then
        kagami.teleport(self, {position = START, rotation = {0, 0, 0, 1}})
        state[1] = 0
        kagami.set(self, "ScriptState", {values = state})
        return
    end
    if kagami.pressed(FORM) then
        local target = if state[2] == 0 then "cube-form" else "roller-form"
        if kagami.copy_body_form(self, kagami.find(target)) then
            state[2] = 1 - state[2]
            kagami.set(self, "ScriptState", {values = state})
        end
        return
    end

    local grounded = false
    for _, contact in kagami.contacts(self) do
        if not contact.sensor and contact.phase ~= "Exit" and contact.normal[2] < -0.3 then
            grounded = true
            break
        end
    end
    if not grounded then
        return
    end

    local yaw = -kagami.axis(YAW) * 1.8 * kagami.dt
    if yaw ~= 0 and kagami.turn_body(self, yaw) then
        state[1] = (state[1] + yaw) % (2 * math.pi)
        kagami.set(self, "ScriptState", {values = state})
    end

    local axis = kagami.axis(ROLL)
    if axis == 0 then
        return
    end
    local x, z = -math.cos(state[1]), math.sin(state[1])
    local angular = kagami.body_velocity(self).angular
    local along = x * angular[1] + z * angular[3]
    local target = axis * (if state[2] == 0 then 9 else 7)
    local drive = (if state[2] == 0 then 24.0 else 60.0) * kagami.dt
    local gain = if state[2] == 0 then 0.06 else 0.16
    local impulse = math.clamp((target - along) * gain, -drive, drive)
    kagami.angular_impulse(self, {x * impulse, 0, z * impulse})
end
