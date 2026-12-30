-- SPDX-License-Identifier: Apache-2.0
function tick(self)
    local state = kagami.get(self, "ScriptState").values
    local x = state[1] + 1.7 * math.sin(kagami.tick() * kagami.dt * 1.3 + state[4])
    kagami.set(self, "Transform", {position = {x, state[2], state[3]}})
end
