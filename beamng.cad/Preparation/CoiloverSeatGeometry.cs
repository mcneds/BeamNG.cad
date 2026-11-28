using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class CoiloverFitSpring
    {
        [DataMember(Name="mean_diameter_m")] public double MeanDiameterM;
        [DataMember(Name="wire_diameter_m")] public double WireDiameterM;
        [DataMember(Name="turns")] public double Turns;
        [DataMember(Name="winding")] public string Winding;
        [DataMember(Name="appearance",EmitDefaultValue=false)] public VisualAppearance Appearance;

        internal static CoiloverFitSpring From(CoiloverHelixSpec spring,string name)
        {
            if(spring==null||!CoiloverSeatGeometry.Positive(spring.WireDiameterM)||
                !CoiloverSeatGeometry.Positive(spring.MeanDiameterM)||spring.MeanDiameterM<=spring.WireDiameterM||
                !CoiloverSeatGeometry.Positive(spring.Turns)||spring.Turns<1||spring.Turns>100||
                (spring.Winding!="right"&&spring.Winding!="left"))
                throw new InvalidOperationException(name+": enter a mean diameter greater than the wire diameter, 1–100 turns, and a winding direction.");
            return new CoiloverFitSpring {MeanDiameterM=spring.MeanDiameterM,WireDiameterM=spring.WireDiameterM,Turns=spring.Turns,Winding=spring.Winding};
        }

        internal double Rise(double span,string name)
        {
            if(!CoiloverSeatGeometry.Positive(span)||span<=WireDiameterM)
                throw new InvalidOperationException(name+": the spring seat span is reversed or too short for the wire.");
            var radius=MeanDiameterM/2;
            var angle=2*Math.PI*Turns;
            double CosTilt(double advance)=>radius/Math.Sqrt(radius*radius+(advance/angle)*(advance/angle));
            double low=0,high=span;
            for(var i=0;i<64;i++)
            {
                var mid=(low+high)/2;
                if(mid+WireDiameterM*CosTilt(mid)<span)low=mid;
                else high=mid;
            }
            var rise=(low+high)/2;
            if(rise/Turns*CosTilt(rise)<=WireDiameterM)
                throw new InvalidOperationException(name+": adjacent turns overlap at this seat spacing.");
            return rise;
        }
    }

    [DataContract] internal sealed class CoiloverFit
    {
        [DataMember(Name="mode")] public string Mode;
        [DataMember(Name="axis_point",EmitDefaultValue=false)] public double[] AxisPoint;
        [DataMember(Name="axis_direction",EmitDefaultValue=false)] public double[] AxisDirection;
        [DataMember(Name="housing_seat")] public double[] HousingSeat;
        [DataMember(Name="housing_seat_normal")] public double[] HousingNormal;
        [DataMember(Name="shaft_seat")] public double[] ShaftSeat;
        [DataMember(Name="shaft_seat_normal")] public double[] ShaftNormal;
        [DataMember(Name="separator_housing_seat",EmitDefaultValue=false)] public double[] SeparatorHousingSeat;
        [DataMember(Name="separator_shaft_seat",EmitDefaultValue=false)] public double[] SeparatorShaftSeat;
        [DataMember(Name="housing_datum",EmitDefaultValue=false)] public double[] HousingDatum;
        [DataMember(Name="separator_datum",EmitDefaultValue=false)] public double[] SeparatorDatum;
        [DataMember(Name="tender_side")] public string TenderSide;
        [DataMember(Name="main")] public CoiloverFitSpring Main;
        [DataMember(Name="tender",EmitDefaultValue=false)] public CoiloverFitSpring Tender;
    }

    internal sealed class CoiloverSeatGeometry
    {
        internal const string ShockAxisSelectionHint="Select a SolidWorks reference axis or a cylindrical face on this shock.";
        private const double AxisToleranceM=.0001;
        private const double AngularTolerance=.0001;
        private readonly ISldWorks app;
        private readonly ModelDoc2 model;
        private readonly FrameSelection selection;
        private readonly ComponentDefinition owner;
        private readonly JointWorkspace workspace;
        private List<Tuple<Component2,Body2>> shockBodies;
        private readonly Dictionary<string,CoiloverReference> picks;
        private readonly SelectionNormalizer normalizer;
        private static readonly string[] FaceKeys={
            "housing_seat","shaft_seat","separator_housing_seat","separator_shaft_seat",
            "housing_datum","separator_datum","housing_concentric","separator_concentric","main_donor","tender_donor"};
        private static readonly string[] OriginalKeys={"main_original","tender_original"};

        private CoiloverSeatGeometry(ISldWorks app,ModelDoc2 model,ComponentDefinition owner,JointWorkspace workspace)
        {
            this.app=app;this.model=model;this.owner=owner;
            this.workspace=workspace;
            selection=new FrameSelection(app,model,true);
            normalizer=new SelectionNormalizer(model);
            selection.ValidateDocument();
            picks=owner.AppearanceCoilover?.Procedure?.Picks??new Dictionary<string,CoiloverReference>();
        }

        internal static CoiloverReference Capture(ISldWorks app,ModelDoc2 model,ComponentDefinition owner,JointWorkspace workspace,string key)
            =>new CoiloverSeatGeometry(app,model,owner,workspace).Capture(key);
        internal static CoiloverMeasuredGeometry MeasureOriginal(ISldWorks app,ModelDoc2 model,ComponentDefinition owner,JointWorkspace workspace,string key)
            =>new CoiloverSeatGeometry(app,model,owner,workspace).MeasureOriginal(key);
        internal static void Show(ISldWorks app,ModelDoc2 model,ComponentDefinition owner,JointWorkspace workspace,string key)
            =>new CoiloverSeatGeometry(app,model,owner,workspace).Show(key);
        internal static (CoiloverFit Fit,CoiloverMeshAssignment[] Pieces) Package(ISldWorks app,ModelDoc2 model,ComponentDefinition owner,JointWorkspace workspace)
            =>new CoiloverSeatGeometry(app,model,owner,workspace).Package();
        internal static IReadOnlyList<CoiloverNativeSpring> NativeSprings(ISldWorks app,ModelDoc2 model,
            ComponentDefinition owner,JointWorkspace workspace,double[] shockTop,double[] shockBottom)
            =>new CoiloverSeatGeometry(app,model,owner,workspace).NativeSprings(shockTop,shockBottom);

        private string Reference(object entity)
        {
            if(!(model.Extension.GetPersistReference3(entity) is byte[] bytes)||bytes.Length==0)
                throw new InvalidOperationException("SolidWorks could not save a durable coilover reference.");
            return Convert.ToBase64String(bytes);
        }

        private object Resolve(string reference)
        {
            if(string.IsNullOrEmpty(reference))throw new InvalidOperationException("A coilover reference is missing. Pick it again.");
            var result=model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(reference),out var status);
            return status==0&&result!=null?result:throw new InvalidOperationException("A coilover reference is unavailable. Pick it again.");
        }

        private bool Same(object first,object second)=>first!=null&&second!=null&&
            app.IsSame(first,second)==(int)swObjectEquality.swObjectSame;

        private CoiloverReference Capture(string key)
        {
            if(key!="axis"&&!FaceKeys.Contains(key)&&!OriginalKeys.Contains(key))
                throw new ArgumentException("Choose a coilover reference slot.",nameof(key));
            var manager=(SelectionMgr)model.SelectionManager;
            if(manager.GetSelectedObjectCount2(-1)!=1)
                throw new InvalidOperationException("Select one SolidWorks entity for "+Label(key)+".");
            var value=manager.GetSelectedObject6(1,-1);
            var component=manager.GetSelectedObjectsComponent4(1,-1) as Component2;
            var componentRef=component==null?null:Reference(component);
            var body=value as Body2??(value as Face2)?.GetBody() as Body2;
            if(OriginalKeys.Contains(key))
                value=body??throw new InvalidOperationException("Select the original spring body or one of its faces.");
            if(key=="axis"&&!(value is Face2)&&!(value is Feature feature&&feature.GetSpecificFeature2() is RefAxis))
                throw new InvalidOperationException(ShockAxisSelectionHint);
            if(FaceKeys.Contains(key)&&!(value is Face2))
                throw new InvalidOperationException("Select a face for "+Label(key)+".");

            var selected=new SelectionReference {Reference=Reference(value),ComponentReference=componentRef,
                Kind=value is Body2?"body":value is Face2?"face":"axis"};
            if(component!=null)component=normalizer.Available(component,true);
            value=Resolve(selected.Reference);
            body=value as Body2??(value as Face2)?.GetBody() as Body2;
            var bodyRef=body==null?null:ScopedBody(component,body);
            if(selected.Kind=="body")selected=bodyRef;
            var name=component==null?((Feature)value).Name:component.Name2+(body==null?"":" / "+body.Name);
            var captured=new CoiloverReference {Name=name,Document=selection.Document,Configuration=selection.Configuration,
                Selection=selected,Body=bodyRef};
            captured.Selection.Name=name;
            CheckPick(key,captured);
            return captured;
        }

        private SelectionReference ScopedBody(Component2 component,Body2 body)
        {
            if(component==null)throw new InvalidOperationException("Select the body in its assembly occurrence.");
            var bodyType=(swBodyType_e)body.GetType();
            if(bodyType!=swBodyType_e.swSolidBody&&bodyType!=swBodyType_e.swSheetBody)
                throw new InvalidOperationException("Select a solid or surface body in this shock's assembly occurrence.");
            var instanceBodies=(component.GetBodies3((int)bodyType,out var _) as object[]??Array.Empty<object>())
                .OfType<Body2>().ToArray();
            var instanceBody=instanceBodies.FirstOrDefault(candidate=>Same(candidate,body));
            if(instanceBody==null)
            {
                var bodyName=body.Name;
                var named=instanceBodies.Where(candidate=>candidate.Name==bodyName).Take(2).ToArray();
                if(named.Length==1)instanceBody=named[0];
            }
            if(instanceBody==null)throw new InvalidOperationException("The selected body cannot be identified in this assembly occurrence.");
            return new SelectionReference {Kind="body",Reference=Reference(instanceBody),ComponentReference=Reference(component),Name=component.Name2+" / "+instanceBody.Name};
        }

        private static string Label(string key)=>key.Replace('_',' ');

        private CoiloverReference Pick(string key,bool optional=false)
        {
            if(!picks.TryGetValue(key,out var pick)||pick?.Selection==null)
            {
                if(optional)return null;
                throw new InvalidOperationException(owner.Name+": capture the "+Label(key)+".");
            }
            CheckPick(key,pick);
            return pick;
        }

        private CoiloverMeasuredGeometry MeasureOriginal(string key)
        {
            var saved=OriginalKeys.Contains(key)?Pick(key,true)?.Body:null;
            if(saved==null||!(Entity(saved) is Body2 body))return null;
            var instance=Occurrence(saved);
            var origin=Map(instance,new double[3],false);
            var basis=new[]{Map(instance,new[]{1d,0,0},true),Map(instance,new[]{0d,1,0},true),Map(instance,new[]{0d,0,1},true)};
            // Instance bodies are already scoped to the referenced configuration. Their geometry
            // is in part coordinates, so include the occurrence transform when determining winding.
            double[] Position(double[] p)=>new[] {
                origin[0]+p[0]*basis[0][0]+p[1]*basis[1][0]+p[2]*basis[2][0],
                origin[1]+p[0]*basis[0][1]+p[1]*basis[1][1]+p[2]*basis[2][1],
                origin[2]+p[0]*basis[0][2]+p[1]*basis[1][2]+p[2]*basis[2][2]
            };
            return CoiloverBodyMeasurement.Measure(body,Position,Length(basis[0]));
        }

        private object Entity(SelectionReference saved)
        {
            if(!string.IsNullOrEmpty(saved.ComponentReference))
                normalizer.Available((Component2)Resolve(saved.ComponentReference),true);
            return Resolve(saved.Reference);
        }

        private FrameAssignment ShockAssignment()
        {
            AssignmentInspection.CheckDocument(owner,false,selection.Document);
            return AssignmentInspection.Capture(owner,false);
        }

        private bool ContainsBody(IEnumerable<Tuple<Component2,Body2>> bodies,SelectionReference body)
        {
            var instance=Resolve(body.ComponentReference);var entity=Entity(body);
            return bodies.Any(pair=>Same(pair.Item1,instance)&&Same(pair.Item2,entity));
        }

        private bool SameBody(SelectionReference first,SelectionReference second)=>Same(Entity(first),Entity(second))&&
            Same(Occurrence(first),Occurrence(second));

        private void CheckPick(string key,CoiloverReference pick)
        {
            if(!ComponentAssignments.SameDocument(selection.Document,pick.Document)||selection.Configuration!=pick.Configuration)
                throw new InvalidOperationException(owner.Name+": recapture the "+Label(key)+" in the active assembly configuration.");
            var entity=Entity(pick.Selection);
            if(key=="axis"&&pick.Selection.Kind=="axis")
            {
                if(!(entity is Feature feature&&feature.GetSpecificFeature2() is RefAxis))
                    throw new InvalidOperationException("The saved shock axis is unavailable. Pick it again.");
                return;
            }
            if(shockBodies==null)shockBodies=selection.SnapshotBodies(ShockAssignment());
            if(pick.Body==null||!ContainsBody(shockBodies,pick.Body))
                throw new InvalidOperationException(owner.Name+": pick the "+Label(key)+" on a body in this shock's CAD assignment.");
            if(OriginalKeys.Contains(key))
            {
                if(!(entity is Body2))throw new InvalidOperationException("Pick the original spring body.");
                return;
            }
            if(!(entity is Face2 face))throw new InvalidOperationException("The saved "+Label(key)+" is not a face. Pick it again.");
            var component=(Component2)Resolve(pick.Selection.ComponentReference);
            var actualBody=ScopedBody(component,(Body2)face.GetBody());
            if(!Same(Entity(actualBody),Entity(pick.Body)))
                throw new InvalidOperationException("The saved "+Label(key)+" changed its owning body. Pick it again.");
            var surface=(Local(component,face) as Face2)?.GetSurface() as Surface;
            if(key=="axis"||key.EndsWith("_concentric",StringComparison.Ordinal))
            {
                if(surface?.IsCylinder()!=true)
                    throw new InvalidOperationException(key=="axis"?ShockAxisSelectionHint:"Pick a cylindrical face for "+Label(key)+".");
            }
            else if(!key.EndsWith("_donor",StringComparison.Ordinal)&&surface?.IsPlane()!=true)
                throw new InvalidOperationException("Pick a planar face for "+Label(key)+".");
        }

        private void Show(string key)
        {
            var pick=Pick(key);
            var item=Entity(pick.Selection);
            var select=((SelectionMgr)model.SelectionManager).CreateSelectData();
            var worked=item is Feature feature?feature.Select2(false,0):
                item is Body2 body?body.Select2(false,select):item is Entity entity&&entity.Select4(false,select);
            if(!worked)throw new InvalidOperationException("SolidWorks could not highlight the "+Label(key)+".");
        }

        private object Local(Component2 component,object item)
        {
            if(component==null)return item;
            var part=component.GetModelDoc2() as ModelDoc2??throw new InvalidOperationException("Resolve the selected shock component.");
            return part.Extension.GetCorresponding2(item)??throw new InvalidOperationException("Could not map the shock reference to its part. Pick it again.");
        }

        private double[] Map(Component2 component,double[] xyz,bool direction)
        {
            var transform=component?.Transform2;
            if(transform!=null)
            {
                var math=(MathUtility)app.GetMathUtility();
                xyz=direction?(double[])((MathVector)((MathVector)math.CreateVector(xyz)).MultiplyTransform(transform)).ArrayData:
                    (double[])((MathPoint)((MathPoint)math.CreatePoint(xyz)).MultiplyTransform(transform)).ArrayData;
            }
            return AxisMapping.Matrix(AxisMapping.Standard).Select(row=>Dot(row,xyz)).ToArray();
        }

        private Component2 Occurrence(SelectionReference saved)=>string.IsNullOrEmpty(saved.ComponentReference)?null:
            (Component2)Resolve(saved.ComponentReference);

        private (double[] Point,double[] Direction) Geometry(CoiloverReference pick)
        {
            var saved=pick.Selection;var item=Entity(saved);var instance=Occurrence(saved);
            if(saved.Kind=="axis")
            {
                // RefAxis parameters are expressed in their feature document.
                var feature=Local(instance,item) as Feature;
                var axis=feature?.GetSpecificFeature2() as RefAxis;
                var ends=axis?.GetRefAxisParams() as double[];
                if(ends?.Length!=6)throw new InvalidOperationException("The shock reference axis is invalid.");
                var start=ends.Take(3).ToArray();
                return (Map(instance,start,false),Unit(Map(instance,Subtract(ends.Skip(3).ToArray(),start),true)));
            }
            var surface=(Surface)((Face2)Local(instance,item)).GetSurface();
            var plane=surface.IsPlane();
            var data=(double[])(plane?surface.PlaneParams:surface.CylinderParams);
            return (Map(instance,data.Skip(plane?3:0).Take(3).ToArray(),false),
                Unit(Map(instance,data.Skip(plane?0:3).Take(3).ToArray(),true)));
        }

        private CoiloverFit Read()
        {
            var procedure=owner.AppearanceCoilover.Procedure;
            var dual=CoiloverAppearance.IsDual(owner);
            var housingPick=Pick("housing_seat");
            var shaftPick=Pick("shaft_seat");
            var main=Pick("main_original").Body;
            var originals=new List<SelectionReference>{main};
            var hardware=new List<SelectionReference>{housingPick.Body,shaftPick.Body};
            if(dual)
            {
                var tender=Pick("tender_original").Body;
                if(SameBody(main,tender))
                    throw new InvalidOperationException(owner.Name+": pick separate original main and tender spring bodies.");
                originals.Add(tender);
                hardware.Add(Pick("housing_concentric").Body);
                var separator=Pick("separator_concentric").Body;
                hardware.Add(separator);
                if(new[]{Pick("separator_housing_seat"),Pick("separator_shaft_seat"),Pick("separator_datum",true)}
                    .Any(pick=>pick!=null&&!SameBody(pick.Body,separator)))
                    throw new InvalidOperationException(owner.Name+": pick both separator seats and its distance datum on the selected separator body.");
                var datum=Pick("housing_datum",true);
                if(datum!=null)hardware.Add(datum.Body);
                if(SameBody(separator,housingPick.Body)||SameBody(separator,shaftPick.Body))
                    throw new InvalidOperationException(owner.Name+": the separator must be a separate body from the two outer seats.");
            }
            if(originals.Any(original=>hardware.Any(body=>SameBody(original,body))))
                throw new InvalidOperationException(owner.Name+": choose original spring bodies separate from the picked seats and hardware.");
            var housing=Geometry(housingPick);
            var shaft=Geometry(shaftPick);
            var result=new CoiloverFit {Mode=dual?"dual":"single",HousingSeat=housing.Point,HousingNormal=housing.Direction,
                ShaftSeat=shaft.Point,ShaftNormal=shaft.Direction,TenderSide=procedure.TenderSide,
                Main=CoiloverFitSpring.From(procedure.Main,owner.Name+" / main spring")};
            result.Main.Appearance=Finish("main",procedure.Main);
            if(!dual)return result;
            if(result.TenderSide!="housing"&&result.TenderSide!="shaft")
                throw new InvalidOperationException(owner.Name+": choose which side holds the tender spring.");
            var axis=Geometry(Pick("axis"));
            result.AxisPoint=axis.Point;
            result.AxisDirection=Dot(axis.Direction,Subtract(shaft.Point,housing.Point))<0?Scale(axis.Direction,-1):axis.Direction;
            foreach(var key in new[]{"housing_concentric","separator_concentric"})
            {
                var cylinder=Geometry(Pick(key));
                if(!Parallel(cylinder.Direction,result.AxisDirection)||
                    Length(Cross(Subtract(cylinder.Point,result.AxisPoint),result.AxisDirection))>AxisToleranceM)
                    throw new InvalidOperationException(owner.Name+": the "+Label(key)+" must be concentric with the shock axis.");
            }
            var innerHousing=Geometry(Pick("separator_housing_seat"));
            var innerShaft=Geometry(Pick("separator_shaft_seat"));
            var datumHousing=Pick("housing_datum",true);
            var datumSeparator=Pick("separator_datum",true);
            var outerDatum=datumHousing==null?housing:Geometry(datumHousing);
            var innerDatum=datumSeparator==null?innerHousing:Geometry(datumSeparator);
            if(new[]{housing.Direction,shaft.Direction,innerHousing.Direction,innerShaft.Direction,outerDatum.Direction,innerDatum.Direction}
                .Any(normal=>!Parallel(normal,result.AxisDirection)))
                throw new InvalidOperationException(owner.Name+": select seat and distance datum faces perpendicular to the shock axis.");
            result.SeparatorHousingSeat=innerHousing.Point;result.SeparatorShaftSeat=innerShaft.Point;
            result.HousingDatum=outerDatum.Point;result.SeparatorDatum=innerDatum.Point;
            result.Tender=CoiloverFitSpring.From(procedure.Tender,owner.Name+" / tender spring");
            result.Tender.Appearance=Finish("tender",procedure.Tender);
            return result;
        }

        private (CoiloverFit Fit,CoiloverMeshAssignment[] Pieces) Package()
        {
            var fit=Read();
            var owned=selection.BodyReferences(ShockAssignment());
            string BodyId(string key)=>selection.BodyIds(new FrameAssignment {Configuration=selection.Configuration,
                Selections=new List<SelectionReference>{picks[key].Body}}).Single();
            void RemoveOriginal(string key)
            {
                if(!owned.Remove(BodyId(key)))
                    throw new InvalidOperationException(owner.Name+": recapture the "+Label(key)+" on an assigned CAD body.");
            }
            RemoveOriginal("main_original");
            var separatorId=fit.Mode=="dual"?BodyId("separator_concentric"):null;
            if(separatorId!=null)RemoveOriginal("tender_original");
            var housing=new HashSet<string>(CoiloverAppearance.ClassifiedIds(owner,workspace,"housing"));
            var shaft=new HashSet<string>(CoiloverAppearance.ClassifiedIds(owner,workspace,"shaft"));
            string Kind(string id)
            {
                if(id==separatorId)return "separator";
                var inHousing=housing.Contains(id);var inShaft=shaft.Contains(id);
                if(inHousing==inShaft)return "body";
                return inHousing?"housing":"shaft";
            }
            var pieces=owned.GroupBy(pair=>Kind(pair.Key)).Select(group=>new CoiloverMeshAssignment {
                Kind=group.Key,SourceDocument=selection.Document,Configuration=selection.Configuration,
                Selections=group.Select(pair=>pair.Value).ToList(),BodyIds=group.Select(pair=>pair.Key).ToList()
            }).ToArray();
            if(separatorId!=null&&!pieces.Any(piece=>piece.Kind=="separator"))
                throw new InvalidOperationException(owner.Name+": recapture the separator on an assigned CAD body.");
            return (fit,pieces);
        }

        private SelectionReference Donor(string role)
        {
            var face=Pick(role+"_donor",true);
            var original=Pick(role+"_original");
            if(face!=null&&(!Same(Entity(face.Body),Entity(original.Body))||
                !Same(Occurrence(face.Body),Occurrence(original.Body))))
                throw new InvalidOperationException(owner.Name+": pick the "+role+" finish from its original spring body.");
            return face?.Selection??original.Body;
        }

        private VisualAppearance Finish(string role,CoiloverHelixSpec spec)
        {
            if(!spec.CopyAppearance)return null;
            var donor=Donor(role);
            var shape=Entity(donor);
            var face=shape as Face2;
            var body=shape as Body2??(Body2)face.GetBody();
            var reader=new SolidWorksAppearances(app,Occurrence(donor),body,new SolidWorksAppearances.Scene(model));
            var faces=face==null?((object[])body.GetFaces()).Cast<Face2>().ToArray():new[]{face};
            var finish=reader.Read(faces[0]);
            if(faces.Skip(1).Any(candidate=>!SolidWorksAppearances.Same(finish,reader.Read(candidate))))
                throw new InvalidOperationException(owner.Name+": the "+role+" spring has mixed finishes. Pick a donor face.");
            return new VisualAppearance {BaseColor=finish.BaseColor,Roughness=finish.Roughness,Metallic=finish.Metallic,
                TextureFile=File.Exists(finish.TextureFile)?finish.TextureFile:null};
        }

        private IReadOnlyList<CoiloverNativeSpring> NativeSprings(double[] shockTop,double[] shockBottom)
        {
            var fit=Read();
            if(fit.Mode=="single")
            {
                if(shockTop?.Length!=3||shockBottom?.Length!=3)
                    throw new InvalidOperationException(owner.Name+": review both shock-eye locations before updating the SolidWorks springs.");
                var inverted=Dot(Subtract(shockBottom,shockTop),Subtract(fit.ShaftSeat,fit.HousingSeat))<0;
                fit.AxisPoint=inverted?shockBottom:shockTop;
                var end=inverted?shockTop:shockBottom;
                fit.AxisDirection=Unit(Subtract(end,fit.AxisPoint));
            }
            if(!Parallel(fit.AxisDirection,fit.HousingNormal)||!Parallel(fit.AxisDirection,fit.ShaftNormal))
                throw new InvalidOperationException(owner.Name+": the spring seat faces must be perpendicular to the shock axis.");
            var result=new List<CoiloverNativeSpring>();
            double Station(double[] p)=>Dot(Subtract(p,fit.AxisPoint),fit.AxisDirection);
            void AddSpring(string role,CoiloverFitSpring spec,double first,double last,CoiloverHelixSpec settings)
            {
                var original=Pick(role+"_original").Body;
                var span=last-first;var rise=spec.Rise(span,owner.Name+" / "+role+" spring");
                var seed=Enumerable.Range(0,3).OrderBy(i=>Math.Abs(fit.AxisDirection[i])).First();
                var basis=new double[3];basis[seed]=1;
                double[] Cad(double[] p)=>AxisMapping.ToCad(p,AxisMapping.Standard);
                result.Add(new CoiloverNativeSpring {
                    Role=role,StartM=Cad(Add(fit.AxisPoint,Scale(fit.AxisDirection,first+(span-rise)/2))),
                    Axis=Cad(fit.AxisDirection),Radial=Cad(Unit(Cross(fit.AxisDirection,basis))),
                    RiseM=rise,MeanDiameterM=spec.MeanDiameterM,WireDiameterM=spec.WireDiameterM,Turns=spec.Turns,Clockwise=spec.Winding=="right",
                    OriginalBody=original,TargetComponentReference=original.ComponentReference,
                    FinishBody=settings.CopyAppearance?Donor(role):null
                });
            }
            var procedure=owner.AppearanceCoilover.Procedure;
            var start=Station(fit.HousingSeat);var finish=Station(fit.ShaftSeat);
            if(fit.Mode=="single")AddSpring("main",fit.Main,start,finish,procedure.Main);
            else
            {
                var spacing=procedure.SeparatorDatumDistanceM??owner.CoiloverSpring.CrossoverCompressionM;
                if(!Positive(spacing))throw new InvalidOperationException(owner.Name+": enter a positive visual separator spacing.");
                var delta=spacing-(Station(fit.SeparatorDatum)-Station(fit.HousingDatum));
                var midHousing=Station(fit.SeparatorHousingSeat)+delta;
                var midShaft=Station(fit.SeparatorShaftSeat)+delta;
                if(midShaft<midHousing)throw new InvalidOperationException(owner.Name+": the two separator seat faces are reversed.");
                var tenderAtHousing=fit.TenderSide=="housing";
                AddSpring("main",fit.Main,tenderAtHousing?midShaft:start,tenderAtHousing?finish:midHousing,procedure.Main);
                AddSpring("tender",fit.Tender,tenderAtHousing?start:midShaft,tenderAtHousing?midHousing:finish,procedure.Tender);
                if(Math.Abs(delta)>1e-8)
                {
                    var original=Pick("separator_concentric").Body;
                    result.Add(new CoiloverNativeSpring {Role="separator",OriginalBody=original,FinishBody=original,
                        TargetComponentReference=original.ComponentReference,TranslationM=AxisMapping.ToCad(Scale(fit.AxisDirection,delta),AxisMapping.Standard)});
                }
            }
            return result;
        }

        internal static bool Positive(double n)=>!double.IsNaN(n)&&!double.IsInfinity(n)&&n>0;
        private static double Dot(double[] a,double[] b)=>a.Zip(b,(x,y)=>x*y).Sum();
        private static double Length(double[] a)=>Math.Sqrt(Dot(a,a));
        private static double[] Scale(double[] a,double k)=>a.Select(x=>x*k).ToArray();
        private static double[] Add(double[] a,double[] b)=>a.Zip(b,(x,y)=>x+y).ToArray();
        private static double[] Subtract(double[] a,double[] b)=>a.Zip(b,(x,y)=>x-y).ToArray();
        private static double[] Cross(double[] a,double[] b)=>new[]{a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]};
        private static double[] Unit(double[] a)
        {
            var length=Length(a);
            if(!Positive(length)||length<=1e-8)throw new InvalidOperationException("The shock axis needs two distinct finite points.");
            return Scale(a,1/length);
        }
        private static bool Parallel(double[] first,double[] second)=>Length(Cross(first,second))<=AngularTolerance;
    }
}
