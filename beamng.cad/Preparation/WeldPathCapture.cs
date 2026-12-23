using System;
using System.Collections.Generic;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    internal static class WeldPathCapture
    {
        private const double JoinTolerance = .0001;
        private const double ChordTolerance = .00005;

        internal static WeldSeam Capture(ISldWorks app, ModelDoc2 model, FrameSelection selection,
            ComponentDefinition panel, ComponentDefinition frame)
        {
            var manager = (SelectionMgr)model.SelectionManager;
            var count = manager.GetSelectedObjectCount2(-1);
            if (count < 2)
                throw new InvalidOperationException("Select ordered panel edges or two weld stops, plus one supporting Frame face, edge, or body.");
            var picks = Enumerable.Range(1, count).Select(index =>
            {
                var item = manager.GetSelectedObject6(index, -1);
                var owner = manager.GetSelectedObjectsComponent4(index, -1) as Component2 ?? (item as Entity)?.GetComponent() as Component2;
                var body = SelectedBody(selection, app, item, owner);
                var kind = (swSelectType_e)manager.GetSelectedObjectType3(index, -1);
                var label = body.Name ?? owner?.Name2;
                return (Index:index, Item:item, Owner:owner, BodyId:body.Id, Description:$"Pick {index} ({kind})"+(label==null?"":$" {label}"));
            }).ToArray();
            var supports = picks.Where(pick => pick.BodyId!=null && frame.BodyIds.Contains(pick.BodyId)).ToArray();
            if (supports.Length == 0)
                throw new InvalidOperationException("Select one supporting face, edge, or body assigned to Frame. Current selections: "+
                    string.Join(", ", picks.Select(pick => pick.Description))+".");
            if (supports.Length > 1)
                throw new InvalidOperationException("Select one supporting Frame tube for this weld. Frame selections: "+
                    string.Join(", ", supports.Select(pick => pick.Description))+".");
            var support = supports[0];
            var selected = picks.Where(pick => pick.Index!=support.Index).ToArray();
            var anchors = new MountAnchors(app, model);
            var path = new List<double[]>();
            if (selected.All(pick => pick.Item is Edge))
            {
                for (var i = 0; i < selected.Length; i++)
                {
                    var pick = selected[i];
                    if (!panel.BodyIds.Contains(pick.BodyId))
                        throw new InvalidOperationException(pick.Description+": choose an edge from the CAD body assigned to "+panel.Name+".");
                    Join(path, Sample((Edge)pick.Item, point => anchors.WeldPosition(point, pick.Owner)), i == 1);
                }
            }
            else if (selected.Length == 2 && selected.All(pick => pick.Item is Vertex || pick.Item is SketchPoint ||
                         pick.Item is RefPoint || pick.Item is Feature))
                path.AddRange(selected.Select(pick => anchors.WeldStop(pick.Item, pick.Owner)));
            else
                throw new InvalidOperationException("Select a connected sequence of panel edges or exactly two vertices, reference points, or sketch points for the weld path. The supporting Frame pick can be anywhere in the selection order.");
            if (path.Count < 2 || path.Any(point => point.Any(v => double.IsNaN(v) || double.IsInfinity(v))))
                throw new InvalidOperationException("The selected weld path cannot be evaluated in assembly coordinates.");
            return new WeldSeam {SupportBodyId=support.BodyId, Path=path.ToArray()};
        }

        private static (string Id,string Name) SelectedBody(FrameSelection selection, ISldWorks app, object item, Component2 owner)
        {
            var body = item as Body2 ?? (item as Face2)?.GetBody() as Body2 ?? (item as Edge)?.GetBody() as Body2;
            if (body == null || owner == null) return (null,body?.Name);
            var label = owner.Name2+" / "+body.Name;
            var bodies = (owner.GetBodies3(-1, out _) as object[] ?? Array.Empty<object>()).OfType<Body2>().ToArray();
            var same = bodies.Where(candidate => app.IsSame(candidate,body)==(int)swObjectEquality.swObjectSame).ToArray();
            var named = same.Length==0 && !string.IsNullOrEmpty(body.Name) ? bodies.Where(candidate => candidate.Name==body.Name).ToArray() : same;
            return (named.Length==1?selection.BodyId(owner, named[0]):null,label);
        }

        private static double Distance(double[] a, double[] b) => Math.Sqrt(a.Zip(b, (x, y) => (x-y)*(x-y)).Sum());

        private static void Join(List<double[]> path, List<double[]> edge, bool allowReverseFirst)
        {
            if (path.Count == 0) { path.AddRange(edge); return; }
            if (allowReverseFirst && Distance(path.Last(), edge[0]) > JoinTolerance && Distance(path.Last(), edge.Last()) > JoinTolerance)
                path.Reverse();
            if (Distance(path.Last(), edge[0]) > JoinTolerance) edge.Reverse();
            if (Distance(path.Last(), edge[0]) > JoinTolerance)
                throw new InvalidOperationException("The selected edges do not form a connected path in selection order.");
            path.AddRange(edge.Skip(1));
        }

        private static List<double[]> Sample(Edge edge, Func<double[],double[]> toAssembly)
        {
            var curve = edge.GetCurve() as Curve;
            var bounds = edge.GetCurveParams3();
            if (curve == null || bounds == null || bounds.UMaxValue <= bounds.UMinValue)
                throw new InvalidOperationException("A selected weld edge has no usable CAD curve.");
            double[] Evaluate(double u) => curve.Evaluate2(u, 0) is double[] p && p.Length >= 3
                ? toAssembly(p) : throw new InvalidOperationException("SolidWorks could not evaluate the selected weld edge.");
            var first = Evaluate(bounds.UMinValue);
            var last = Evaluate(bounds.UMaxValue);
            var path = new List<double[]> {first};
            void Split(double from, double to, double[] a, double[] b, int depth)
            {
                var middle = (from+to)/2;
                var m = Evaluate(middle);
                var linear = a.Zip(b, (x,y)=>(x+y)/2).ToArray();
                if (Distance(a, b) <= .025 && Distance(m, linear) <= ChordTolerance && depth > 0)
                {
                    path.Add(b);
                    return;
                }
                if (depth >= 14) throw new InvalidOperationException("The selected edge cannot be sampled to the weld tolerance. Select a shorter edge path.");
                Split(from, middle, a, m, depth+1);
                Split(middle, to, m, b, depth+1);
            }
            Split(bounds.UMinValue, bounds.UMaxValue, first, last, 0);
            return path;
        }
    }
}
