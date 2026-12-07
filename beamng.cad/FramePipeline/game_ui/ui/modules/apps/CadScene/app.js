angular.module('beamng.apps').directive('cadScene', function () {
  return {
    restrict: 'EA',
    template: '<div class="bngApp" style="padding:8px;overflow:auto">' +
      '<label>Map <input ng-model="map"></label><label> Record (s) <input type="number" ng-model="seconds" min="0.1" step="0.1"></label>' +
      '<p><label>Position x,y,z (m) <input ng-model="position"></label> <button ng-click="addVehicle()">Add current vehicle</button></p>' +
      '<label>Box size x,y,z (m) <input ng-model="size"></label> <button ng-click="addBox()">Add box</button>' +
      '<p ng-repeat="v in vehicles">{{v.model}} {{v.revision | limitTo:12}} at {{v.position.join(", ")}} <button ng-click="vehicles.splice($index,1)">Remove</button></p>' +
      '<p ng-repeat="b in boxes">Box {{b.size.join(" × ")}} at {{b.position.join(", ")}} <button ng-click="boxes.splice($index,1)">Remove</button></p>' +
      '<button ng-click="run()" ng-disabled="!vehicles.length">Run scene</button> {{message}}</div>',
    link: function (scope) {
      scope.map = 'smallgrid'; scope.seconds = 1; scope.position = '0,0,1'; scope.size = '2,2,1'
      scope.vehicles = []; scope.boxes = []
      let pending = null
      function vector(input,positive) {
        const fields = String(input).split(',').map(x => x.trim())
        const values = fields.map(Number)
        if (fields.length !== 3 || fields.some(x => !x) || values.some(x => !Number.isFinite(x) || (positive && x <= 0))) {
          scope.message = 'Enter three coordinates or three positive dimensions.'; return null
        }
        return values
      }
      scope.addVehicle = function () {
        pending = vector(scope.position,false)
        if (pending) bngApi.engineLua("extensions.load('cadVariant'); extensions.cadVariant.inspect()")
      }
      scope.$on('CadVariantState', function (_, data) {
        if (!pending) return
        const position = pending; pending = null
        scope.$evalAsync(function () {
          if (!data.loaded || !data.loaded.model) { scope.message = data.message; return }
          scope.vehicles.push({model:data.loaded.model,revision:data.loaded.revision,position:position})
        })
      })
      scope.addBox = function () {
        const position = vector(scope.position,false), size = vector(scope.size,true)
        if (position && size) scope.boxes.push({kind:'box',position:position,size:size})
      }
      scope.run = function () {
        if (!/^[\w-]+$/.test(scope.map) || !(scope.seconds > 0) || !Number.isFinite(scope.seconds)) {
          scope.message = 'Enter a map identifier and positive recording duration.'; return
        }
        const plan = {version:1,map:scope.map,seconds:scope.seconds,vehicles:scope.vehicles,primitives:scope.boxes}
        bngApi.engineLua("extensions.load('cadScene'); extensions.cadScene.setup("+bngApi.serializeToLua(angular.fromJson(angular.toJson(plan)))+")")
      }
      scope.$on('CadSceneState',function (_,state) {
        scope.$evalAsync(function () { scope.message = state.reason || state.state })
      })
    }
  }
})
