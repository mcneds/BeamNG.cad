using System.Runtime.Serialization;
using System.Threading.Tasks;

namespace BeamNG.Cad.ConstructionFixture
{
    internal sealed class OrdinaryHelper { }

    [DataContract]
    public sealed class SavedSettings
    {
        [DataMember] public double Offset;
    }

    public sealed class OwnedEdit
    {
        private OwnedEdit() { }
        public static OwnedEdit Begin() { return new OwnedEdit(); }
        public void Commit() { }
    }

    public sealed class OpenEdit
    {
        internal OpenEdit() { }
        public int Value { get; internal set; }
        public void Commit() { }
    }

    public static class NativeApi
    {
        public static Task<OpenEdit> BeginAsync() { return Task.FromResult(new OpenEdit()); }
    }
}
