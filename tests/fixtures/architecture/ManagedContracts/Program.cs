using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

internal static class Program
{
    private static int checks;
    private static string Json<T>(T value) => JsonSerializer.Serialize(value,
        new JsonSerializerOptions { IncludeFields=true });
    private static void Check(bool value,string message)
    { if(!value)throw new Exception(message);checks++; }
    private static void Refuses(Action action,string message)
    {
        try { action(); } catch(InvalidOperationException) { checks++;return; }
        throw new Exception("Accepted: "+message);
    }
    private static FrameAssignment Selection(string reference) => new FrameAssignment {
        Configuration="Default",Selections=new List<SelectionReference> {
            new SelectionReference { Kind="body",Reference=reference,ComponentReference="occurrence" }
        }
    };

    private static void CoiloverContracts()
    {
        var owner=new ComponentDefinition();
        foreach(var kind in new[]{"housing","shaft","spring"})
        {
            var selection=Selection(kind);var ids=new List<string>{kind};
            CoiloverAppearance.Assign(owner,kind,selection,ids,"fixture.SLDASM");
            selection.Selections[0].Reference="edited draft";ids[0]="edited draft";
        }
        CoiloverAppearance.Validate(owner,"fixture.SLDASM");
        var appearance=owner.AppearanceCoilover;
        Check(appearance.Pieces.All(p=>p.Selections.Single().Reference==p.Kind && p.BodyIds.Single()==p.Kind),
            "accepted assignments must not alias an editable input draft");
        Check(owner.Selections.Count==0 && owner.BodyIds.Count==0,"appearance cannot acquire physical ownership");
        var restored=JsonSerializer.Deserialize<CoiloverAppearance>(Json(appearance),
            new JsonSerializerOptions { IncludeFields=true });
        Check(restored.Pieces.Count==3 && restored.Pieces[0].Selections[0].Reference=="housing",
            "serialized coilover assignments remain readable");
        owner.AppearancePackageState="ready";owner.AppearancePackageError="existing diagnostic";
        var directory=Path.Combine(Path.GetTempPath(),"contract-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        try
        {
            var path=Path.Combine(directory,"saved-project.json");File.WriteAllText(path,Json(owner));
            var pinned=File.ReadAllBytes(path);
            void Reject(FrameAssignment draft,List<string> ids,string kind="housing",string source="fixture.SLDASM")
            {
                var previous=Json(owner);var pieces=appearance.Pieces;var housing=pieces.Single(p=>p.Kind=="housing");
                Refuses(()=>CoiloverAppearance.Assign(owner,kind,draft,ids,source),"invalid coilover replacement");
                Check(ReferenceEquals(owner.AppearanceCoilover,appearance) && ReferenceEquals(pieces,appearance.Pieces) &&
                    pieces.Contains(housing) && Json(owner)==previous && File.ReadAllBytes(path).SequenceEqual(pinned),
                    "refusal must preserve the appearance, list, housing, diagnostics and saved bytes");
            }
            Reject(new FrameAssignment { Configuration="Default",Selections=new List<SelectionReference>{null} },new List<string>{"new"});
            Reject(Selection(" "),new List<string>{"new"});
            Reject(Selection("new"),new List<string>{null});
            Reject(Selection("new"),new List<string>{"new","new"});
            Reject(Selection("new"),new List<string>{"shaft"});
            Reject(Selection("new"),new List<string>{"new"},"typo");
            Reject(new FrameAssignment { Selections=Selection("new").Selections },new List<string>{"new"});
            Reject(Selection("new"),new List<string>{"new"},source:"");
            var oldShaft=appearance.Pieces.Single(p=>p.Kind=="shaft");
            CoiloverAppearance.Assign(owner,"housing",Selection("replacement"),new List<string>{"replacement"},"fixture.SLDASM");
            Check(appearance.Pieces.Count==3 && appearance.Pieces.Contains(oldShaft) &&
                appearance.Pieces.Single(p=>p.Kind=="housing").BodyIds.Single()=="replacement" &&
                owner.AppearancePackageState=="pending" && owner.AppearancePackageError==null,
                "legitimate replacement preserves unrelated pieces and invalidates the package");

            owner.AppearanceCoilover.Procedure=new CoiloverProcedure { Enabled=true };
            owner.CoiloverSpring=new CoiloverSpring { Mode="auto" };
            CoiloverMeshAssignment Piece(string kind,string body) => new CoiloverMeshAssignment {
                Kind=kind,SourceDocument="companion.SLDASM",Configuration="Default",
                Selections=Selection(body).Selections,BodyIds=new List<string>{body}
            };
            // Rebinding all pieces may exchange existing IDs. Dormant records remain serialized.
            var rebound=new[]{Piece("housing","shaft"),Piece("shaft","replacement"),
                Piece("spring","shaft"),Piece("separator","retained-separator")};
            CoiloverAppearance.Rebind(owner,rebound);
            Check(appearance.Pieces.Count==4 && appearance.Pieces.Single(p=>p.Kind=="spring").BodyIds.Single()=="shaft" &&
                appearance.Pieces.Single(p=>p.Kind=="separator").BodyIds.Single()=="retained-separator",
                "single-rate procedural rebind retains dormant legacy spring and separator records");
            Check(appearance.Pieces.Single(p=>p.Kind=="housing").BodyIds.Single()=="shaft" &&
                appearance.Pieces.Single(p=>p.Kind=="shaft").BodyIds.Single()=="replacement",
                "batch rebind must validate final ownership without rejecting a legitimate identity exchange");
            rebound[0].BodyIds[0]="changed caller draft";
            Check(appearance.Pieces.Single(p=>p.Kind=="housing").BodyIds.Single()=="shaft",
                "rebound pieces are detached from caller drafts");
            var beforeRebind=Json(owner);var savedPieces=appearance.Pieces;
            Refuses(()=>CoiloverAppearance.Rebind(owner,new[]{Piece("housing","same"),Piece("shaft","same")}),
                "duplicate active ownership after rebind");
            Check(Json(owner)==beforeRebind && ReferenceEquals(savedPieces,appearance.Pieces),
                "refused batch rebind preserves all active and dormant pieces");
            Refuses(()=>CoiloverAppearance.Assign(owner,"separator",Selection("new"),new List<string>{"new"},"fixture.SLDASM"),
                "new assignment cannot invent an inactive separator");
        }
        finally { Directory.Delete(directory,true); }
    }

    private static void MountContracts()
    {
        var model=new ModelDoc2();var resolver=new MountAnchors(new FixtureApp(),model);
        string Reference(object value) => Convert.ToBase64String((byte[])model.Extension.GetPersistReference3(value));
        var first=new Component2 { Transform2=new MathTransform { Translation=new[]{10d,0d,0d} } };
        var second=new Component2();
        var rootPoint=new RefPoint { Coordinates=new[]{1d,2d,3d} };
        var localPoint=new SketchPoint { X=1,Y=2,Z=3,Owner=first };
        MountAnchor Anchor(object point,Component2 owner) => new MountAnchor {
            ComponentId="fixture",CoordinateSpace=owner==null?"assembly":"component",
            ComponentReference=owner==null?null:Reference(owner),References=new List<string>{Reference(point)},
            BodyReferences=new List<string>{null},Position=new[]{99d,98d,97d},LocalPosition=new[]{9d,8d,7d},
            CircleAxis=new[]{0d,1d,0d},Status="resolved"
        };
        var selected=new List<object>{rootPoint,localPoint};model.SelectionManager.Picks=selected;
        var root=Anchor(rootPoint,null);resolver.Update(root);
        Check(root.Position.SequenceEqual(new[]{1d,-3d,2d}),"assembly datum resolves in its actual frame");
        var component=Anchor(localPoint,first);resolver.Update(component);
        Check(component.Position.SequenceEqual(new[]{11d,-3d,2d}),"component datum resolves in its own occurrence");
        Check(ReferenceEquals(model.SelectionManager.Picks,selected) && selected.Count==2,
            "successful resolution restores the user's selection list");

        var opposite=Anchor(new SketchPoint { X=2,Y=2,Z=3,Owner=second },second);
        opposite.ComponentId="other";
        ComponentDefinition Assigned(MountAnchor point) => new ComponentDefinition {
            Id=point.ComponentId,Selections=new List<SelectionReference> {
                new SelectionReference { ComponentReference=point.ComponentReference }
            }
        };
        var project=new VehicleProject {
            Components={Assigned(component),Assigned(opposite)},Anchors={component,opposite}
        };
        var strap=new LimitStrap {
            AnchorA=component.Id,AnchorB=opposite.Id,OwnerA=component.ComponentId,OwnerB=opposite.ComponentId,
            TautLengthM=10,StiffnessNPerM=20000,ExtensionDampingNsPerM=10
        };
        LimitStrap.Apply(project,resolver,null,strap);
        LimitStrap.ValidateSave(project,null);
        strap.StiffnessNPerM++;
        Refuses(()=>LimitStrap.ValidateSave(project,null),"changed stiffness after validation");
        strap.StiffnessNPerM--;
        opposite.Offset[0]=0.1;
        Refuses(()=>LimitStrap.ValidateSave(project,null),"changed offset after validation");
        opposite.Offset[0]=0;
        var selection=project.Components[1].Selections[0];
        selection.ComponentReference=component.ComponentReference;
        Refuses(()=>LimitStrap.ValidateSave(project,null),"reassigned owner after validation");
        selection.ComponentReference=opposite.ComponentReference;
        opposite.References[0]=Reference(localPoint);
        Refuses(()=>LimitStrap.ValidateSave(project,null),"swapped reference after validation");
        Refuses(()=>LimitStrap.Apply(project,resolver,strap,strap),"foreign mount occurrence");
        opposite.References[0]=Reference(new SketchPoint { X=2,Y=2,Z=3,Owner=second });
        LimitStrap.Store(project,resolver,strap,strap);
        Refuses(()=>LimitStrap.ValidateSave(project,null),"reuse after commit on a fresh destination");
        Check(project.LimitStraps.Single()==strap && opposite.Position.SequenceEqual(new[]{2d,-3d,2d}),
            "resolved strap saved by its owner");

        void Reject(MountAnchor anchor,string reason)
        {
            var before=Json(anchor);var position=anchor.Position;var bodies=anchor.BodyReferences;
            var references=anchor.References;var picks=model.SelectionManager.Picks;
            Refuses(()=>resolver.Update(anchor),reason);
            Check(Json(anchor)==before && ReferenceEquals(anchor.Position,position) &&
                ReferenceEquals(anchor.BodyReferences,bodies) && ReferenceEquals(anchor.References,references),
                "rejected mount must preserve geometry, references, offsets and status");
            Check(ReferenceEquals(picks,model.SelectionManager.Picks) && model.SelectionManager.Suspended.Count==0,
                "rejected mount must restore the original selection, even if selection itself fails");
        }
        Reject(Anchor(rootPoint,first),"assembly datum claiming a component occurrence");
        Reject(Anchor(localPoint,null),"component datum claiming assembly space");
        Reject(Anchor(localPoint,second),"datum claiming another component occurrence");
        var saved=Anchor(rootPoint,first);var beforeEdit=Json(saved);
        var draft=saved.CopyForResolution();draft.Name="proposed name";draft.Offset=new[]{.1,.2,.3};
        Refuses(()=>resolver.Update(draft),"refused mount editor draft");
        Check(Json(saved)==beforeEdit,"rejected editor draft leaves the original name and offsets unchanged");
        model.Extension.RefuseSelection=true;Reject(Anchor(rootPoint,null),"unselectable datum");
        model.Extension.RefuseSelection=false;model.Extension.ThrowSelection=true;
        Reject(Anchor(rootPoint,null),"native selection exception");model.Extension.ThrowSelection=false;
        var invalid=Anchor(rootPoint,null);invalid.Offset=new[]{double.NaN,0d,0d};
        // The serialized fixture fingerprint cannot encode NaN; retain the exact object state directly.
        var priorPosition=invalid.Position;var priorStatus=invalid.Status;
        Refuses(()=>resolver.Update(invalid),"non-finite offset");
        Check(ReferenceEquals(priorPosition,invalid.Position) && invalid.Status==priorStatus && double.IsNaN(invalid.Offset[0]),
            "invalid offset preserves the editable record");
        var owner=new ComponentDefinition { Id="fixture",Selections=new List<SelectionReference>{new SelectionReference { Reference="physical" }} };
        model.SelectionManager.Picks=new List<object>{rootPoint};
        var captured=resolver.CapturePoints(owner);
        Check(captured.Length==1 && captured[0].Position.SequenceEqual(new[]{1d,-3d,2d}),
            "the capture caller resolves and validates a legitimate assembly datum");
        Check(model.SelectionManager.SuspendCount==model.SelectionManager.ResumeCount,"all selection scopes are restored");
    }

    public static void Main()
    {
        CoiloverContracts();MountContracts();
        Console.WriteLine(checks+" managed engineering contracts passed");
    }
}
