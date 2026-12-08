using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.Serialization;

namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class CoiloverSpring
    {
        [DataMember] public string Mode="auto";
        [DataMember] public double MainRateNPerM=30000;
        [DataMember] public double TenderRateNPerM=15000;
        [DataMember] public double CrossoverCompressionM=.01;
    }
    [DataContract] internal sealed class CoiloverMeshAssignment
    {
        [DataMember] public string Kind;
        [DataMember] public string SourceDocument;
        [DataMember] public string Configuration;
        [DataMember] public List<SelectionReference> Selections=new List<SelectionReference>();
        [DataMember] public List<string> BodyIds=new List<string>();
        [DataMember] public string GeometryDirectory;
    }
    [DataContract] internal sealed class CoiloverHelixSpec
    {
        [DataMember] public double MeanDiameterM;
        [DataMember] public double WireDiameterM;
        [DataMember] public double Turns;
        [DataMember] public string Winding="right";
        [DataMember] public bool CopyAppearance;

        internal CoiloverHelixSpec Copy()=>(CoiloverHelixSpec)MemberwiseClone();
    }

    internal sealed class CoiloverMeasuredGeometry
    {
        internal CoiloverMeasuredGeometry(CoiloverHelixSpec geometry, bool estimatedTurns, bool variablePitch = false)
        {
            Geometry = geometry;
            EstimatedTurns = estimatedTurns;
            VariablePitch = variablePitch;
        }

        internal CoiloverHelixSpec Geometry { get; }
        internal bool HasTurns => Geometry.Turns > 0;
        internal bool EstimatedTurns { get; }
        internal bool VariablePitch { get; }
    }
    [DataContract] internal sealed class CoiloverReference
    {
        [DataMember] public string Name;
        [DataMember] public string Document;
        [DataMember] public string Configuration;
        [DataMember] public SelectionReference Selection;
        [DataMember(EmitDefaultValue=false)] public SelectionReference Body;
    }
    [DataContract] internal sealed class CoiloverProcedure
    {
        [DataMember] public bool Enabled;
        [DataMember] public string TenderSide="housing";
        [DataMember(EmitDefaultValue=false)] public double? SeparatorDatumDistanceM;
        [DataMember] public CoiloverHelixSpec Main=new CoiloverHelixSpec();
        [DataMember] public CoiloverHelixSpec Tender=new CoiloverHelixSpec();
        [DataMember] public Dictionary<string,CoiloverReference> Picks=new Dictionary<string,CoiloverReference>();
        [DataMember(EmitDefaultValue=false)] public CoiloverNativeSpringState NativeState;

        internal CoiloverProcedure Copy()=>new CoiloverProcedure {
            Enabled=Enabled,TenderSide=TenderSide,SeparatorDatumDistanceM=SeparatorDatumDistanceM,Main=Main?.Copy(),Tender=Tender?.Copy(),
            Picks=new Dictionary<string,CoiloverReference>(Picks??new Dictionary<string,CoiloverReference>()),
            NativeState=NativeState
        };

        internal CoiloverProcedure SettingsOnly()=>new CoiloverProcedure {
            Enabled=Enabled,TenderSide=TenderSide,SeparatorDatumDistanceM=SeparatorDatumDistanceM,Main=Main?.Copy(),Tender=Tender?.Copy()
        };

        internal static string SettingsKey(CoiloverProcedure value)=>
            CompanionAssemblyLink.Serialized(value?.SettingsOnly(),typeof(CoiloverProcedure));
    }
    [DataContract] internal sealed class CoiloverAppearance
    {
        [DataMember] public string HousingMount="top";
        [DataMember] public List<CoiloverMeshAssignment> Pieces=new List<CoiloverMeshAssignment>();
        [DataMember(EmitDefaultValue=false)] public CoiloverProcedure Procedure;
        [DataMember(EmitDefaultValue=false)] public string FitGeometryDirectory;
        public static readonly string[] Kinds={"housing","shaft","spring"};
        public static bool Supported(ComponentDefinition c)=>c?.MvpRole?.EndsWith("_spring_damper",StringComparison.Ordinal)==true;
        public static bool IsProcedural(ComponentDefinition c)=>c?.AppearanceCoilover?.Procedure?.Enabled==true;
        public static bool IsDual(ComponentDefinition c)=>c?.CoiloverSpring?.Mode=="dual_rate";
        private static readonly string[] SinglePicks={"housing_seat","shaft_seat","main_original"};
        private static readonly string[] DualPicks={"axis","housing_concentric","separator_concentric",
            "separator_housing_seat","separator_shaft_seat","tender_original"};
        internal static bool IsConfigured(ComponentDefinition c)
        {
            if(!IsProcedural(c))return false;
            var procedure=c.AppearanceCoilover.Procedure;
            var dual=IsDual(c);
            return HasDimensions(procedure.Main)&&(!dual||HasDimensions(procedure.Tender))&&
                (dual?SinglePicks.Concat(DualPicks):SinglePicks).All(key=>
                    procedure.Picks!=null&&procedure.Picks.TryGetValue(key,out var pick)&&pick?.Selection!=null);
        }
        private static bool HasDimensions(CoiloverHelixSpec spec)=>spec!=null&&
            spec.MeanDiameterM!=0&&spec.WireDiameterM!=0&&spec.Turns!=0;
        public static bool Active(ComponentDefinition c)=>IsProcedural(c)?IsConfigured(c):
            Kinds.All(kind=>c?.AppearanceCoilover?.Pieces?.Count(piece=>piece.Kind==kind&&piece.Selections?.Count>0)==1);
        internal static void UseCadInWorker(ComponentDefinition c)
        {
            if(Supported(c)&&!Active(c))c.AppearanceCoilover=null;
        }
        public static string[] KindsFor(ComponentDefinition c)=>!IsProcedural(c)?Kinds:
            IsDual(c)?new[]{"housing","shaft","separator"}:new[]{"housing","shaft"};
        public static IEnumerable<CoiloverMeshAssignment> ActivePieces(ComponentDefinition c)=>
            c.AppearanceCoilover.Pieces.Where(p=>KindsFor(c).Contains(p.Kind));
        internal static IEnumerable<string> ClassifiedIds(ComponentDefinition c,JointWorkspace workspace,string kind)
        {
            return (workspace?.Members??new List<MovingMember>()).Where(m=>m.ComponentId==c.Id&&m.Kind==kind)
                .SelectMany(m=>m.BodyIds??new List<string>()).Distinct();
        }
        public static FrameAssignment Assignment(CoiloverMeshAssignment piece)=>new FrameAssignment {Configuration=piece.Configuration,Selections=piece.Selections};
        public static void Assign(ComponentDefinition c,string kind,FrameAssignment selection,List<string> ids,string source)
        {
            PreparedAssignment.Create(c,kind,selection,ids,source).Apply();
        }

        internal static void Rebind(ComponentDefinition owner,IEnumerable<CoiloverMeshAssignment> replacements)
        {
            PreparedAssignment.Rebind(owner,replacements).Apply();
        }

        // Saved assignments remain editable records. Only this owner can prepare a replacement.
        private sealed class PreparedAssignment
        {
            private readonly ComponentDefinition owner;
            private readonly CoiloverAppearance appearance;
            private readonly List<CoiloverMeshAssignment> pieces;

            private PreparedAssignment(ComponentDefinition owner,CoiloverAppearance appearance,List<CoiloverMeshAssignment> pieces)
            { this.owner=owner;this.appearance=appearance;this.pieces=pieces; }

            internal static PreparedAssignment Create(ComponentDefinition owner,string kind,FrameAssignment selection,List<string> ids,string source)
            {
                if(!Supported(owner)||!KindsFor(owner).Contains(kind))
                    throw new InvalidOperationException("Choose a coilover group and a moving piece.");
                var candidate=CopyPiece(kind,selection,ids,source);
                var value=owner.AppearanceCoilover??new CoiloverAppearance();
                var existing=Existing(value);
                if(existing.Any(p=>p.Kind!=kind && (kind=="housing"||kind=="shaft"||KindsFor(owner).Contains(p.Kind)) && p.BodyIds.Intersect(ids).Any()))
                    throw new InvalidOperationException("These bodies already belong to another piece of this coilover. Assign separate bodies to each piece.");
                var next=existing.Where(p=>p.Kind!=kind).ToList();
                next.Add(candidate);
                return new PreparedAssignment(owner,value,next);
            }

            internal static PreparedAssignment Rebind(ComponentDefinition owner,IEnumerable<CoiloverMeshAssignment> replacements)
            {
                if(!Supported(owner)||replacements==null)
                    throw new InvalidOperationException("Choose a saved coilover group to rebind.");
                var drafts=replacements.ToArray();
                if(drafts.Length==0||drafts.Any(p=>p==null||
                    !(p.Kind=="housing"||p.Kind=="shaft"||p.Kind=="spring"||p.Kind=="separator"))||
                    drafts.Select(p=>p.Kind).Distinct().Count()!=drafts.Length)
                    throw new InvalidOperationException("Rebind each saved coilover piece once with a supported kind.");
                var candidates=drafts.Select(p=>CopyPiece(p.Kind,Assignment(p),p.BodyIds,p.SourceDocument)).ToArray();
                var value=owner.AppearanceCoilover??new CoiloverAppearance();
                var replaced=new HashSet<string>(candidates.Select(p=>p.Kind));
                var next=Existing(value).Where(p=>!replaced.Contains(p.Kind)).Concat(candidates).ToList();
                // Retain dormant legacy spring/separator records; check overlap only among active pieces.
                var active=next.Where(p=>KindsFor(owner).Contains(p.Kind)).ToArray();
                if(active.SelectMany(p=>p.BodyIds).Distinct().Count()!=active.Sum(p=>p.BodyIds.Count))
                    throw new InvalidOperationException("Active coilover pieces share a body after rebinding.");
                return new PreparedAssignment(owner,value,next);
            }

            private static List<CoiloverMeshAssignment> Existing(CoiloverAppearance value)
            {
                var existing=value.Pieces??new List<CoiloverMeshAssignment>();
                if(existing.Any(p=>p==null||p.BodyIds==null))
                    throw new InvalidOperationException("Repair the saved coilover assignments before replacing a piece.");
                return existing;
            }

            private static CoiloverMeshAssignment CopyPiece(string kind,FrameAssignment selection,List<string> ids,string source)
            {
                if(selection?.Selections==null||selection.Selections.Count==0||ids==null||ids.Count==0)
                    throw new InvalidOperationException("Select the bodies belonging to this coilover piece.");
                if(string.IsNullOrWhiteSpace(source)||string.IsNullOrWhiteSpace(selection.Configuration))
                    throw new InvalidOperationException("Capture the coilover piece in its saved assembly configuration.");
                if(selection.Selections.Any(s=>s==null||string.IsNullOrWhiteSpace(s.Reference))||
                    ids.Any(string.IsNullOrWhiteSpace)||ids.Distinct().Count()!=ids.Count)
                    throw new InvalidOperationException("Choose saved body references and unique body identities for this coilover piece.");
                return new CoiloverMeshAssignment {
                    Kind=kind,Configuration=selection.Configuration,SourceDocument=source,
                    Selections=selection.Selections.Select(s=>new SelectionReference {
                        Kind=s.Kind,Name=s.Name,Reference=s.Reference,ComponentReference=s.ComponentReference
                    }).ToList(),
                    BodyIds=ids.ToList()
                };
            }

            internal void Apply()
            {
                appearance.Pieces=pieces;
                owner.AppearanceCoilover=appearance;
                Pending(owner);
            }
        }
        // Older project files retained the context on the geometry index only.
        internal static void RestoreCaptureContext(ComponentDefinition owner, CoiloverMeshAssignment piece)
        {
            if (!string.IsNullOrWhiteSpace(piece.SourceDocument) && !string.IsNullOrWhiteSpace(piece.Configuration)) return;
            var index = System.IO.Path.Combine(piece.GeometryDirectory ?? "", "geometry.json");
            var hint = owner.Name + " / " + piece.Kind + ": repair the saved coilover assignment in its assembly.";
            if (string.IsNullOrWhiteSpace(piece.GeometryDirectory) || !System.IO.File.Exists(index))
                throw new InvalidOperationException(hint);
            var prior = JsonFile.Read<GeometryPackage>(index);
            var selections = prior.Assignment?.Selections;
            if (prior.Format != "beamng-cad-frame-geometry" || prior.Version != 1 ||
                !ComponentAssignments.SameDocument(prior.SourceDocument, owner.CadSourceDocument) ||
                string.IsNullOrWhiteSpace(prior.Configuration) || prior.Configuration != owner.Configuration ||
                prior.Assignment?.Configuration != prior.Configuration ||
                piece.Selections == null || selections == null || !piece.Selections.Any() ||
                piece.Selections.Count != selections.Count ||
                !new HashSet<Tuple<string,string,string>>(piece.Selections.Select(SelectionKey)).SetEquals(selections.Select(SelectionKey)) ||
                piece.BodyIds == null || prior.Meshes == null || !piece.BodyIds.Any() ||
                !piece.BodyIds.OrderBy(id => id).SequenceEqual(prior.Meshes.Select(m => m.Id).OrderBy(id => id)))
                throw new InvalidOperationException(hint);
            if (string.IsNullOrWhiteSpace(piece.SourceDocument)) piece.SourceDocument = prior.SourceDocument;
            if (string.IsNullOrWhiteSpace(piece.Configuration)) piece.Configuration = prior.Configuration;
        }

        private static Tuple<string,string,string> SelectionKey(SelectionReference value) =>
            Tuple.Create(value.Kind, value.ComponentReference, value.Reference);

        public static void Validate(ComponentDefinition c,string document)
        {
            var value=c?.AppearanceCoilover;
            if(value?.Pieces?.Count<=0||value?.Pieces==null)return;
            if(!Supported(c)||!new[]{"top","bottom"}.Contains(value.HousingMount))throw new InvalidOperationException("Invalid coilover role or housing mount.");
            var pieces=ActivePieces(c).ToArray();
            var missing=Kinds.Where(k=>!pieces.Any(p=>p.Kind==k && p.Selections?.Count>0)).ToArray();
            if(missing.Length>0)throw new InvalidOperationException(c.Name+": the legacy coilover appearance is missing "+string.Join(", ",missing)+".");
            if(pieces.Length!=Kinds.Length||pieces.SelectMany(p=>p.BodyIds).Distinct().Count()!=pieces.Sum(p=>p.BodyIds.Count))
                throw new InvalidOperationException(c.Name+": legacy coilover pieces share a body.");
            if(pieces.Any(p=>!ComponentAssignments.SameDocument(p.SourceDocument,document)))throw new InvalidOperationException(c.Name+": activate the assembly containing the coilover assignments.");
        }
        public static void Pending(ComponentDefinition c){c.AppearancePackageState="pending";c.AppearancePackageError=null;}
    }
}
