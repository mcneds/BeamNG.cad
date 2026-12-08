angular.module('beamng.apps').directive('cadVariant', function () {
  return {
    restrict: 'EA',
    template: '<div class="bngApp" style="padding:8px;overflow:auto"><button ng-click="inspect()">Inspect vehicle</button>' +
      '<p ng-if="state.loaded">Revision {{state.loaded.revision | limitTo:12}} · {{state.loaded.deviceId}} · {{state.loaded.effectiveRatio}}:1</p>' +
      '<label>Reduction <input type="number" step="any" min="0" ng-model="ratio"></label> ' +
      '<button ng-click="tune()" ng-disabled="!state.loaded || !(ratio > 0)">Try ratio</button> ' +
      '<button ng-click="save()" ng-disabled="!state.loaded">Save variant</button> ' +
      '<button ng-if="state.built" ng-click="activate()">Load child</button><p>{{state.message}}</p></div>',
    link: function (scope) {
      function invoke(method) { bngApi.engineLua("extensions.load('cadVariant'); extensions.cadVariant." + method) }
      scope.inspect = function () { invoke('inspect()') }
      scope.tune = function () { if (Number.isFinite(scope.ratio) && scope.ratio > 0) invoke('tune(' + scope.ratio + ')') }
      scope.save = function () { invoke('save()') }
      scope.activate = function () { invoke('activate()') }
      scope.$on('CadVariantState', function (_, data) { scope.$evalAsync(function () { scope.state = data }) })
      scope.inspect()
    }
  }
})
